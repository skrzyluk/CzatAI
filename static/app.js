"use strict";
/* CzatAI - interfejs czatu: rozmowa, historia rozmów, panel parametrów, motyw. */

const $ = (id) => document.getElementById(id);
const el = {
  nowaRozmowa: $("nowa-rozmowa"), listaRozmow: $("lista-rozmow"), szukajRozmow: $("szukaj-rozmow"),
  przyciskParametrow: $("przycisk-parametrow"), panelParametrow: $("panel-parametrow"),
  przyciskDziennika: $("przycisk-dziennika"), panelDziennika: $("panel-dziennika"), zamknijDziennik: $("zamknij-dziennik"),
  listaDziennika: $("lista-dziennika"), licznikDziennika: $("licznik-dziennika"),
  wyborModelu: $("wybor-modelu"), kwantyzacja: $("kwantyzacja"), ladowanie: $("przycisk-ladowania"),
  rodzaj: $("rodzaj-rozmowy"),
  stan: $("stan"), stanTekst: $("stan-tekst"), pasekLadowania: $("ladowanie"), baner: $("baner"),
  wskaznikVram: $("wskaznik-vram"), miernikVram: $("miernik-vram"), tekstVram: $("tekst-vram"),
  miernikRam: $("miernik-ram"), tekstRam: $("tekst-ram"), tekstSzybkosc: $("tekst-szybkosc"), tekstKontekst: $("tekst-kontekst"),
  nazwaModelu: $("nazwa-modelu-naglowek"),
  wiadomosci: $("wiadomosci"), lista: $("lista"), powitanie: $("powitanie"), powitanieKrok: $("powitanie-krok"),
  formularz: $("formularz"), pole: $("pole"), licznik: $("licznik"), wyslij: $("wyslij"), stop: $("stop"),
};

const IKONA = {
  model: '<svg class="i" viewBox="0 0 24 24" aria-hidden="true"><path d="M12 3v4M12 17v4M3 12h4M17 12h4M6 6l2.5 2.5M15.5 15.5 18 18M6 18l2.5-2.5M15.5 8.5 18 6"/></svg>',
  ponow: '<svg class="i" viewBox="0 0 24 24" aria-hidden="true"><path d="M20 11a8 8 0 1 0-2.3 5.7M20 4v7h-7"/></svg>',
  dalej: '<svg class="i" viewBox="0 0 24 24" aria-hidden="true"><path d="m6 7 5 5-5 5M13 7l5 5-5 5"/></svg>',
  kopiuj: '<svg class="i" viewBox="0 0 24 24" aria-hidden="true"><rect x="9" y="9" width="11" height="11" rx="2"/><path d="M5 15V5a2 2 0 0 1 2-2h8"/></svg>',
  edytuj: '<svg class="i" viewBox="0 0 24 24" aria-hidden="true"><path d="M4 20h4L19 9l-4-4L4 16z"/></svg>',
  zapamietaj: '<svg class="i" viewBox="0 0 24 24" aria-hidden="true"><path d="M7 3h10v18l-5-4-5 4z"/></svg>',
};

const OPIS_KWANTYZACJI = { "4bit": "4-bit", "8bit": "8-bit", brak: "pełna precyzja" };

const stan = {
  rozmowa: [],        // {role, content, meta} + pola widoku: trwa, blad, uwaga
  rozmowaId: null,    // null = nowa, jeszcze niezapisana rozmowa
  tytul: "",
  model: null,        // model, z którym prowadzono rozmowę
  prompt: "",         // prompt systemowy tej rozmowy (D19: widoczny i edytowalny)
  parametry: {},      // parametry generowania tej rozmowy
  rodzaj: "",         // D53: rodzaj rozmowy ('' = zwykła); nowa rozmowa zachowuje ostatnio wybrany
  streszczenie: "",   // D66: streszczenie najstarszych wiadomości, które model widzi zamiast nich
  streszczono: 0,     // ile pierwszych wiadomości zastępuje streszczenie
  folder: "",         // D73: folder roboczy rozmowy ('' = bez folderu)
  pliki: false,       // D73: model korzysta z plików folderu
  parametryZ: null,   // D71: repozytorium, którego zalecenia ustawiły parametry tej (nowej) rozmowy
  ustawienia: null,   // /api/ustawienia
  rozmowy: [],        // lista w panelu bocznym
  edycja: null,       // indeks edytowanej wiadomości użytkownika
  generuje: false,
  koniecGenerowania: null,
  silnik: { stan: "brak", kontekst: 8192 },
  modele: [],
  bladPolaczenia: false,
};

// --- narzędzia ---

const fmt = (n) => String(n).replace(/\B(?=(\d{3})+(?!\d))/g, " ");
const gb = (b) => (b / 1024 ** 3).toFixed(1).replace(".", ",");
/** Rozmowa do wysłania: prompt systemowy (jeśli ustawiony) i wiadomości bez pól widoku. */
/** Model załadowany. Status odświeża się co 1,5 s, więc tuż po odpowiedzi bywa jeszcze „generuje” - to nie blokuje
    (własne generowanie pilnuje stan.generuje); inaczej przyciski wiadomości zostawały wyłączone. */
const modelGotowy = () => stan.silnik.stan === "gotowy" || stan.silnik.stan === "generuje";
/** D73: folder, z którego model czyta pliki w tej odpowiedzi ('' = bez plików). */
const folderCzatu = () => (stan.pliki && stan.folder) || "";

// D80: małe modele piszą „zapisałem plik”, nie wywołując zapisu (pomiar D74) - wtedy ostrzeżenie pod odpowiedzią
const DEKLARACJA_ZAPISU = /(?<!\p{L})(?:zapisa(?:łem|łam|ł|ła|no)|utworzy(?:łem|łam|ł|ła|no)|stworzy(?:łem|łam|ł|ła|no)|wygenerowa(?:łem|łam|ł|ła|no)|zosta(?:ł|ła) (?:zapisan|utworzon|stworzon|wygenerowan))(?!\p{L})(?:[^.!?\n]|\.(?=\w)){0,80}|plik\S*(?:[^.!?\n]|\.(?=\w)){0,80}zosta(?:ł|ła) (?:zapisan|utworzon|stworzon|wygenerowan)/iu;

/** Ostrzeżenie, gdy odpowiedź mówi o zapisanym pliku, a w tej odpowiedzi nic nie zapisano (każdy zapis ma kartę zgody). */
function ostrzezenieOZapisie(odp) {
  // „nie zapisałem”, „nie został zapisany” to zaprzeczenie, nie deklaracja zapisu
  const deklaracja = [...odp.content.matchAll(new RegExp(DEKLARACJA_ZAPISU.source, "giu"))]
    .some((m) => !/(?<!\p{L})nie\s+(?:\p{L}+\s+)?$/iu.test(odp.content.slice(Math.max(0, m.index - 25), m.index))
      && !/(?<!\p{L})nie\s+zosta/iu.test(m[0]));
  if (!deklaracja || !/plik|\.(md|txt|jpe?g|png|docx?|pdf)\b/i.test(odp.content)) return null;
  if ((odp.kroki || odp.meta?.kroki || []).some((k) => "plik" in k && k.ok && k.zatwierdzono)) return null;
  const obraz = /\.(jpe?g|png|gif|webp)\b|jpe?g|obraz|grafik|zdjęci/i.test(odp.content);
  return "Model pisze, że zapisał plik, ale w tej odpowiedzi nic nie zostało zapisane – prawdziwy zapis zawsze pokazuje "
    + "kartę „Model chce zapisać plik”. " + (obraz ? "Obrazów (JPEG, PNG) model nie tworzy: zapisuje tylko pliki .md i .txt. " : "")
    + (folderCzatu() ? "Poproś ponownie albo użyj przycisku „Zapisz w folderze” pod odpowiedzią."
      : "Model może zapisywać tylko w folderze rozmowy: wybierz go przyciskiem z folderem w nagłówku czatu.");
}

function historia() {
  // D76: obrazy wiadomości użytkownika idą do modelu przy każdej odpowiedzi (silnik pomija najstarsze, gdy brak miejsca)
  // D79: odpowiedzi bez opisów emocji w nawiasach - model nie powiela ich z wcześniejszych wiadomości
  const wiadomosci = stan.rozmowa.map(({ role, content, meta }) => (
    role === "user" && (meta?.obrazy?.length || meta?.nagrania?.length)
      ? { role, content, obrazy: meta.obrazy || [], nagrania: (meta.nagrania || []).map((n) => n.dane) }  // D94
      : { role, content: role === "assistant" ? bezDidaskaliow(content) + notatkaMediow(meta) : content }));
  const prompt = stan.prompt.trim();
  return prompt ? [{ role: "system", content: prompt }, ...wiadomosci] : wiadomosci;
}

/** D92: model nie widzi obrazu ani utworu z odpowiedzi - w historii dostaje krótką notatkę, co powstało. */
function notatkaMediow(meta) {
  return (meta?.media || []).map((m) => m.rodzaj === "obraz" ? `\n[Utworzono obraz: ${m.opis}]`
    : `\n[Utworzono utwór (${m.dlugosc} s): ${m.opis}${m.tekst ? " - z tekstem piosenki" : " - instrumentalny"}]`).join("");
}

function opisBledu(dane, kod) {
  if (dane && typeof dane.detail === "string") return dane.detail;
  if (dane && Array.isArray(dane.detail)) return "Nieprawidłowe dane: " + dane.detail.map((d) => d.msg).join("; ");
  return `Błąd serwera (${kod}).`;
}

// Serwer odrzuca żądania zmieniające stan bez tego nagłówka (ochrona przed obcymi stronami).
const NAGLOWEK_CZATAI = { "X-CzatAI": "1" };

async function api(sciezka, opcje = {}) {
  const odp = await fetch(sciezka, { ...opcje, headers: { "Content-Type": "application/json", ...NAGLOWEK_CZATAI } });
  let dane = null;
  try { dane = await odp.json(); } catch { /* brak treści */ }
  if (!odp.ok) throw bladApi(dane, odp.status);
  return dane;
}

/** Błąd z odpowiedzi API; kod i czeka_na - karta graficzna zajęta (409 karta_zajeta, D123). */
function bladApi(dane, status) {
  const e = new Error(opisBledu(dane, status));
  e.kod = dane?.kod;
  e.czekaNa = dane?.czeka_na;
  return e;
}

const CZEKANIE_NA_KARTE_MS = 15 * 60_000;

/** D123: karta zajęta (409 karta_zajeta) - ponawiamy co 1 s, najdłużej 15 min, z powodem czekania na widoku.
    przycisk: na czas czekania „Anuluj czekanie”; pokaz(tekst, blad): gdzie widać powód ("" - koniec czekania);
    wlasna: czeka_na oznaczające własną pracę - wtedy nie czekamy; anulowane(): np. Stop przy odpowiedzi. */
async function czekajNaKarte(wykonaj, { przycisk = null, pokaz = (t) => pokazBaner(t, true), wlasna = null,
  anulowane = () => false } = {}) {
  const koniec = Date.now() + CZEKANIE_NA_KARTE_MS;
  let anuluj = false, napis = null, zablokowany = false, czekano = false;
  const naKlik = (e) => { e.stopImmediatePropagation(); e.preventDefault(); anuluj = true; };
  try {
    for (;;) {
      try {
        return await wykonaj();
      } catch (e) {
        if (e.kod !== "karta_zajeta" || (wlasna && e.czekaNa === wlasna) || Date.now() > koniec) throw e;
        czekano = true;
        pokaz(e.message, e);
        if (przycisk && napis === null) {
          napis = przycisk.innerHTML;
          zablokowany = przycisk.disabled;
          przycisk.dataset.czeka = "1";
          przycisk.textContent = "Anuluj czekanie";
          przycisk.disabled = false;
          przycisk.addEventListener("click", naKlik, true);
        }
      }
      await new Promise((r) => setTimeout(r, 1000));
      if (anuluj || anulowane()) {
        const e = new Error("Anulowano czekanie.");
        e.anulowano = true;
        throw e;
      }
    }
  } finally {
    if (napis !== null) {
      przycisk.removeEventListener("click", naKlik, true);
      delete przycisk.dataset.czeka;
      przycisk.innerHTML = napis;
      przycisk.disabled = zablokowany;
    }
    if (czekano) pokaz("");
  }
}

/** D123: model czatu oddał kartę Studio (albo głosowi) i wróci sam - wiadomość można pisać i wysłać. */
const czatWroci = () => Boolean(stan.silnik.karta?.powod);

function opisPowrotuCzatu() {
  const k = stan.silnik.karta;
  if (k.pracuje && (k.wlasciciel === "grafika" || k.wlasciciel === "muzyka")) {
    return `Model czatu wróci, gdy Studio skończy ${k.wlasciciel === "grafika" ? "obraz" : "utwór"}.`;
  }
  return "Napisz wiadomość – model czatu wróci po wysłaniu.";
}

let banerDo = 0; // do kiedy komunikat po akcji użytkownika ma pierwszeństwo przed komunikatami o stanie silnika

/** Komunikat po akcji (błąd, informacja) - widoczny co najmniej 10 s, status silnika go nie nadpisze. */
function pokazBaner(tekst, info = false) {
  banerDo = tekst ? Date.now() + 10_000 : 0;
  el.baner.textContent = tekst;
  el.baner.classList.toggle("info", info);
  el.baner.hidden = !tekst;
}

/** Komunikat wynikający ze stanu silnika (odświeżany co 1,5 s) - nie zasłania świeżych komunikatów po akcji. */
function banerStanu(tekst, info = false) {
  if (Date.now() < banerDo) return;
  el.baner.textContent = tekst;
  el.baner.classList.toggle("info", info);
  el.baner.hidden = !tekst;
}

// --- Markdown ---

marked.setOptions({ gfm: true, breaks: true });
DOMPurify.addHook("afterSanitizeAttributes", (wezel) => {
  if (wezel.tagName === "A") {
    wezel.setAttribute("target", "_blank");
    wezel.setAttribute("rel", "noopener noreferrer");
  }
});
// Bez obrazków i stylów: obrazek z zewnętrznego adresu ujawniłby rozmowę w sieci (D7).
// SVG (<image href>, <use>) i atrybut background też pobierają zasoby - całe, bo pojedyncze elementy łatwo przeoczyć (D45).
const PURIFY = {
  FORBID_TAGS: ["img", "style", "form", "input", "button", "textarea", "select", "iframe", "video", "audio", "source",
    "svg", "math"],
  FORBID_ATTR: ["style", "background"],
};

function przyciskKopiuj(tekst, maly = false) {
  const b = document.createElement("button");
  b.type = "button";
  b.className = "btn btn-g btn-male";
  b.innerHTML = IKONA.kopiuj + "<span>Kopiuj</span>";
  if (maly) b.style.height = "28px";
  b.addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(tekst());
      b.lastChild.textContent = "Skopiowano";
    } catch {
      b.lastChild.textContent = "Nie udało się";
    }
    setTimeout(() => { b.lastChild.textContent = "Kopiuj"; }, 1500);
  });
  return b;
}

/** D79: bez opisów emocji i gestów w nawiasach i gwiazdkach („(śmieje się)”, „(ha ha)”, „*zastanawia się*”) -
    ton nadaje głos. Zwykłe nawiasy i wyróżnienia zostają. Ta sama reguła: glos.py (bez_didaskaliow). */
const CZASOWNIKI_DIDASKALIOW = new Set((
  "śmieje śmieję uśmiecha uśmiecham chichocze chichoczę rechocze parska parskam wzdycha wzdycham pyta pytam mówi "
  + "mówię szepcze szepczę mruga mrugam przytula przytulam całuje całuję kiwa kiwam patrzy patrzę zerka zerkam "
  + "zastanawia zastanawiam krzyczy krzyczę płacze płaczę rumieni rumienię puszcza puszczam ziewa ziewam macha macham "
  + "wzrusza wzruszam mruczy mruczę klaszcze klaszczę przewraca przewracam drapie drapię kręci kręcę marszczy marszczę "
  + "chrząka chrząkam szlocha cmoka cmokam laughs smiles sighs giggles winks").split(" "));
const WTRACENIE = /\s*(?:\(([^()\n]{1,60})\)|(?<![*\p{L}\p{N}_])\*([^*\n]{1,60})\*(?![*\p{L}\p{N}_]))/gu;

function didaskalia(tresc) {
  const t = tresc.trim().toLowerCase();
  const slowa = t.match(/\p{L}+/gu) || [];
  if (!slowa.length || slowa.length > 6 || /\d/.test(t)) return false;
  if (slowa.every((s) => /^(?:ha|he|hi|cha|hah)+$/.test(s))) return true;
  return CZASOWNIKI_DIDASKALIOW.has(slowa[0]) || slowa.some((s) => ["się", "śmiech", "uśmiech", "westchnienie", "śmiechem"].includes(s));
}

function bezDidaskaliow(tekst) {
  const wynik = tekst.split(/(```[\s\S]*?(?:```|$)|`[^`\n]*`)/).map((c, i) => (i % 2 ? c  // kod bez zmian
    : c.replace(WTRACENIE, (cale, a, b) => (didaskalia(a ?? b) ? "" : cale)))).join("");
  return wynik === tekst ? tekst : wynik.replace(/[ \t]+([,.!?…])/g, "$1").trim();
}

function renderujMarkdown(kontener, tekst) {
  kontener.innerHTML = DOMPurify.sanitize(marked.parse(tekst), PURIFY);
  for (const kod of kontener.querySelectorAll("pre > code")) {
    const pre = kod.parentElement;
    const jezyk = (kod.className.match(/language-([\w+#.-]+)/) || [])[1] || "";
    if (jezyk && hljs.getLanguage(jezyk)) hljs.highlightElement(kod);
    else kod.classList.add("hljs");
    const blok = document.createElement("div");
    blok.className = "blok-kodu";
    const naglowek = document.createElement("div");
    naglowek.className = "blok-kodu-naglowek";
    const etykieta = document.createElement("span");
    etykieta.textContent = jezyk || "kod";
    naglowek.append(etykieta, przyciskKopiuj(() => kod.textContent, true));
    pre.replaceWith(blok);
    blok.append(naglowek, pre);
  }
}

function dodajKursor(kontener) {
  const kursor = document.createElement("span");
  kursor.className = "kursor";
  kursor.setAttribute("aria-hidden", "true");
  const ostatni = kontener.lastElementChild;
  (ostatni && /^(P|LI|H\d)$/.test(ostatni.tagName) ? ostatni : kontener).append(kursor);
}

// --- widok rozmowy ---

function blisko_dolu() {
  const w = el.wiadomosci;
  return w.scrollHeight - w.scrollTop - w.clientHeight < 120;
}

function przewin(wymus = false) {
  if (wymus || blisko_dolu()) el.wiadomosci.scrollTop = el.wiadomosci.scrollHeight;
}

function przycisk(ikona, tekst, akcja, wylaczony = false) {
  const b = document.createElement("button");
  b.type = "button";
  b.className = "btn btn-g btn-male";
  b.innerHTML = ikona + `<span>${tekst}</span>`;
  b.disabled = wylaczony;
  b.addEventListener("click", akcja);
  return b;
}

function widokUzytkownika(w, i) {
  const wiersz = document.createElement("div");
  wiersz.className = "wiad-user";
  if (stan.edycja === i) {
    const edycja = document.createElement("div");
    edycja.className = "edycja";
    const pole = document.createElement("textarea");
    pole.value = w.content;
    pole.setAttribute("aria-label", "Edytuj wiadomość");
    const przyciski = document.createElement("div");
    const anuluj = przycisk("", "Anuluj", () => { stan.edycja = null; renderuj(); });
    const zapisz = przycisk("", "Zapisz i wyślij", () => zapiszEdycje(i, pole.value));
    zapisz.className = "btn btn-p btn-male";
    pole.addEventListener("keydown", (e) => {
      if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); zapiszEdycje(i, pole.value); }
      if (e.key === "Escape") { e.stopPropagation(); stan.edycja = null; renderuj(); }
    });
    przyciski.append(anuluj, zapisz);
    edycja.append(pole, przyciski);
    wiersz.append(edycja);
    setTimeout(() => { pole.focus(); pole.setSelectionRange(pole.value.length, pole.value.length); });
    return wiersz;
  }
  const dymek = document.createElement("div");
  dymek.className = "dymek";
  if (w.meta?.obrazy?.length && typeof widokObrazow === "function") dymek.append(widokObrazow(w.meta.obrazy));  // D76
  if (w.meta?.nagrania?.length && typeof widokNagran === "function") dymek.append(widokNagran(w.meta.nagrania));  // D94
  dymek.append(w.content);
  const akcje = nowy("div", "akcje");
  akcje.append(przycisk(IKONA.edytuj, "Edytuj", () => { stan.edycja = i; renderuj(); }, stan.generuje),
    przycisk(IKONA.zapamietaj, "Zapamiętaj", () => zapamietaj(w)));
  if (w.meta?.warianty?.length > 1) akcje.append(przelacznikWariantow(w));  // D78: wersje wiadomości po edycji
  wiersz.append(dymek, akcje);
  return wiersz;
}

function widokModelu(w, i) {
  const porownanie = typeof widokPorownania === "function" && widokPorownania(w, i);  // porownanie.js (D77)
  if (porownanie) return porownanie;
  const wiersz = document.createElement("div");
  wiersz.className = "wiad-model";
  const awatar = document.createElement("div");
  awatar.className = "awatar";
  awatar.setAttribute("aria-hidden", "true");
  awatar.innerHTML = IKONA.model;
  const kol = document.createElement("div");
  kol.className = "tresc-kol";

  // D104: adresy, których nie było w wynikach wyszukiwania - zapisane z odpowiedzią, więc widać je też po powrocie
  const linki = w.meta?.zmyslone_linki;
  for (const tekstUwagi of [w.uwaga, linki?.length && `Tych adresów nie było w wynikach wyszukiwania – model mógł je zmyślić: `
    + `${linki.join(", ")}. Sprawdź je przed otwarciem albo poproś: „wyszukaj w internecie…”.`].filter(Boolean)) {
    const uwaga = document.createElement("div");
    uwaga.className = "uwaga";
    uwaga.textContent = tekstUwagi;
    kol.append(uwaga);
  }
  const kroki = w.kroki || w.meta?.kroki;
  if (kroki?.length) kol.append(widokKrokow(kroki));
  if (w.zgoda) kol.append(widokZgody(w));
  if (w.myslenie ?? w.meta?.myslenie) kol.append(widokMysli(w));  // 6.5a.6
  const tresc = document.createElement("div");
  tresc.className = "tresc";
  w._tresc = tresc;
  if (w.content) renderujMarkdown(tresc, bezDidaskaliow(w.content));  // D79: także w zapisanych wcześniej
  if (w.trwa) dodajKursor(tresc);
  kol.append(tresc);
  const media = typeof widokMediow === "function" && widokMediow(w);  // media.js (D92): obraz / utwór w odpowiedzi
  if (media) kol.append(media);

  if (w.blad) {
    const blad = document.createElement("div");
    blad.className = "blad-wiad";
    blad.setAttribute("role", "alert");
    blad.textContent = w.blad;
    kol.append(blad);
  }
  if (w.meta?.linki?.length) kol.append(widokLinkow(w.meta.linki));  // D105
  const zrodla = w.zrodla || w.meta?.zrodla;
  if (zrodla?.length && typeof widokZrodel === "function") kol.append(widokZrodel(zrodla));  // pliki.js (D73)
  if (!w.trwa) {
    const akcje = document.createElement("div");
    akcje.className = "akcje";
    if (i === stan.rozmowa.length - 1) {
      akcje.append(przycisk(IKONA.ponow, "Ponów", ponow, stan.generuje || !modelGotowy()));
      if (w.content && typeof przyciskPorownania === "function") akcje.append(przyciskPorownania(w));  // D77
      if (w.meta?.ucieto) {  // D70: odpowiedź wyczerpała limit długości
        akcje.append(przycisk(IKONA.dalej, "Kontynuuj", kontynuuj, stan.generuje || !modelGotowy()));
      }
    }
    if (w.meta?.warianty?.length > 1) akcje.append(przelacznikWariantow(w));  // D78: także w środku rozmowy
    if (w.content) akcje.append(przyciskKopiuj(() => w.content));
    if (w.content && typeof przyciskCzytaj === "function") akcje.append(przyciskCzytaj(w)); // glos.js
    if (w.content && stan.folder && typeof przyciskZapiszWFolderze === "function") akcje.append(przyciskZapiszWFolderze(w)); // pliki.js
    if (w.meta && w.meta.tokeny != null) {
      const meta = document.createElement("span");
      meta.className = "meta";
      // dowód pod odpowiedzią: gdzie powstała, ile tokenów, w jakim czasie
      const czas = w.meta.czas ?? (w.meta.tok_s ? w.meta.tokeny / w.meta.tok_s : null);
      meta.textContent = `${w.meta.kroki?.some(krokSieci) ? "Lokalnie, z internetem" : "Lokalnie"} · ${fmt(w.meta.tokeny)} tok.`
        + (czas != null ? ` · ${String(Math.round(czas * 10) / 10).replace(".", ",")} s` : "")
        + ` · ${String(w.meta.tok_s).replace(".", ",")} tok/s` + (w.meta.przerwano ? " · zatrzymano" : "")
        + (w.meta.sam ? " · sam zagadał" : "");  // D81
      if (w.meta.model) meta.title = `Model: ${w.meta.model}`;
      akcje.append(meta);
    }
    kol.append(akcje);
  }
  wiersz.append(awatar, kol);
  return wiersz;
}

function renderuj() {
  const naDole = blisko_dolu();
  $("przycisk-faktow").hidden = stan.rozmowaId === null || !stan.rozmowa.some((w) => w.role === "user");  // D113
  const elementy = stan.rozmowa.map((w, i) => (w.meta?.ukryta && typeof widokCiszy === "function" ? widokCiszy(w)  // D81
    : w.role === "user" ? widokUzytkownika(w, i) : widokModelu(w, i)));
  if (stan.streszczenie.trim() && stan.streszczono > 0 && stan.streszczono < elementy.length) {
    elementy.splice(stan.streszczono, 0, granicaStreszczenia());
  }
  el.lista.replaceChildren(...elementy);
  el.powitanie.hidden = stan.rozmowa.length > 0;
  renderujDziennik();
  if (naDole) przewin(true);
}

let odswiezenieStrumienia = null;
function odswiezStrumien(w) {
  if (odswiezenieStrumienia) return;
  odswiezenieStrumienia = setTimeout(() => {
    odswiezenieStrumienia = null;
    if (!w._tresc || !w.trwa) return;
    const naDole = blisko_dolu();
    renderujMarkdown(w._tresc, bezDidaskaliow(w.content));
    dodajKursor(w._tresc);
    if (naDole) przewin(true);
  }, 80);
}

function ustawTytul(tytul) {
  stan.tytul = tytul;
  document.title = tytul ? `${tytul} – CzatAI` : "CzatAI";
}

// --- generowanie ---

async function czytajSSE(strumien, naZdarzenie) {
  const czytnik = strumien.pipeThrough(new TextDecoderStream()).getReader();
  let bufor = "";
  for (;;) {
    const { value, done } = await czytnik.read();
    if (done) break;
    bufor += value;
    let koniec;
    while ((koniec = bufor.indexOf("\n\n")) >= 0) {
      const blok = bufor.slice(0, koniec);
      bufor = bufor.slice(koniec + 2);
      let typ = "message";
      let dane = "";
      for (const linia of blok.split("\n")) {
        if (linia.startsWith("event:")) typ = linia.slice(6).trim();
        else if (linia.startsWith("data:")) dane += linia.slice(5).replace(/^ /, "");
      }
      if (dane) naZdarzenie(typ, JSON.parse(dane));
    }
  }
}

function ustawGenerowanie(trwa) {
  stan.generuje = trwa;
  el.wyslij.hidden = trwa;
  el.stop.hidden = !trwa;
  aktualizujKontrolki();
}

const MAKS_WARIANTOW = 5;  // D68: tyle wersji jednej odpowiedzi zostaje po „Ponów”, najstarsze odpadają

const bezWariantow = (meta) => { const { warianty, wybrany, ...reszta } = meta || {}; return reszta; };

/** D68: nowa odpowiedź po „Ponów” dołącza do wersji poprzedniej; nieudana (pusta) przywraca poprzednią. */
function dolaczWarianty(odp, poprzednia) {
  if (!odp.content) {
    odp.content = poprzednia.content;
    odp.meta = poprzednia.meta;
    return;
  }
  const wczesniejsze = poprzednia.meta?.warianty || [{ content: poprzednia.content, meta: bezWariantow(poprzednia.meta) }];
  const warianty = [...wczesniejsze, { content: odp.content, meta: bezWariantow(odp.meta) }].slice(-MAKS_WARIANTOW);
  odp.meta = { ...bezWariantow(odp.meta), warianty, wybrany: warianty.length - 1 };
}

/** Wiadomość do zapisu w dalszym ciągu wersji - bez pól widoku (trwa, _tresc…). */
const czystaWiadomosc = (w) => ({ role: w.role, content: w.content, meta: w.meta || {} });

/** D78: wybrana wersja wiadomości przed indeksem `i` dostaje dalszy ciąg rozmowy (pole `dalej`). */
function zDalszymCiagiem(w, i) {
  const { warianty = [], wybrany = 0 } = w.meta || {};
  const biezaca = { content: w.content, meta: bezWariantow(w.meta), dalej: stan.rozmowa.slice(i + 1).map(czystaWiadomosc) };
  return warianty.length ? warianty.map((v, k) => (k === wybrany ? biezaca : v)) : [biezaca];
}

/** D68/D78: inna wersja wiadomości (odpowiedzi albo wiadomości użytkownika) razem z jej dalszym ciągiem rozmowy;
    bieżący dalszy ciąg zostaje zapisany przy dotychczasowej wersji. */
async function wybierzWariant(w, k) {
  const { warianty } = w.meta;
  if (stan.generuje || k < 0 || k >= warianty.length) return;
  const i = stan.rozmowa.indexOf(w);
  const wersje = i >= 0 ? zDalszymCiagiem(w, i) : [...warianty];
  const { dalej = [], ...cel } = wersje[k];
  wersje[k] = cel;  // dalszy ciąg wybranej wersji wraca do rozmowy
  w.content = cel.content;
  w.meta = { ...cel.meta, warianty: wersje, wybrany: k };
  if (i >= 0) {
    stan.rozmowa = [...stan.rozmowa.slice(0, i + 1), ...dalej.map((m) => ({ ...m }))];
    if (i < stan.streszczono) ustawStreszczenie("", 0);  // D66: streszczenie opisywało inną wersję
  }
  renderuj();
  policzTokeny();
  await zapiszRozmowe();
}

/** 6.5a.6: tok myślenia modelu - zwinięty blok nad odpowiedzią; w trakcie myślenia nagłówek „Myśli…”. */
function widokMysli(w) {
  const blok = nowy("details", "tok-myslenia");
  blok.open = Boolean(w._myslOtwarte);
  blok.addEventListener("toggle", () => { w._myslOtwarte = blok.open; });
  const czas = w.myslCzas ?? w.meta?.mysl_czas;
  const trwa = w.trwa && w.myslCzas == null;
  blok.append(nowy("summary", "", trwa ? "Myśli…" : `Tok myślenia${czas != null ? ` · ${liczbaPl(czas, 0)} s` : ""}`));
  w._mysl = nowy("div", "tresc-myslenia", (w.myslenie ?? w.meta.myslenie).trim());
  blok.append(w._mysl);
  return blok;
}

/** D105: prośba o link - adresy prosto z wyników wyszukiwania, nie przepisane przez model. */
function widokLinkow(linki) {
  const ramka = nowy("div", "linki-z-wynikow");
  ramka.append(nowy("span", "tekst-etykiety", "Linki z wyników wyszukiwania"));
  const lista = nowy("ul");
  for (const l of linki) {
    const a = nowy("a", null, l.tytul || l.url);
    Object.assign(a, { href: l.url, target: "_blank", rel: "noopener noreferrer", title: l.url });
    const li = nowy("li");
    li.append(a, nowy("span", "adres-linku", ` – ${new URL(l.url).hostname}`));
    lista.append(li);
  }
  ramka.append(lista);
  return ramka;
}

function przelacznikWariantow(w) {
  const { warianty, wybrany } = w.meta;
  const ramka = nowy("span", "warianty");
  const strzalka = (tekst, etykieta, k) => {
    const b = przycisk("", tekst, () => wybierzWariant(w, k), stan.generuje || k < 0 || k >= warianty.length);
    b.classList.add("btn-male", "ib");
    b.setAttribute("aria-label", etykieta);
    return b;
  };
  const uzytkownika = w.role === "user";  // D78: wersje wiadomości po edycji
  const licznik = nowy("span", "licznik-wariantow", `${wybrany + 1}/${warianty.length}`);
  licznik.setAttribute("aria-label", `${uzytkownika ? "Wersja" : "Wariant"} ${wybrany + 1} z ${warianty.length}`);
  ramka.append(strzalka("‹", uzytkownika ? "Poprzednia wersja wiadomości" : "Poprzedni wariant odpowiedzi", wybrany - 1), licznik,
    strzalka("›", uzytkownika ? "Następna wersja wiadomości" : "Następny wariant odpowiedzi", wybrany + 1));
  return ramka;
}

/** poprzednia: odpowiedź zastępowana przez „Ponów” - zostaje jako wariant (D68).
    dalej: ucięta ostatnia odpowiedź, do której model dopisuje ciąg dalszy („Kontynuuj”, D70). */
async function generujOdpowiedz(poprzednia = null, dalej = null) {
  if (typeof przedOdpowiedzia === "function") await przedOdpowiedzia(); // glos.js: stop czytania, karta dla głosu (D56)
  const wiadomosci = dalej ? historia().slice(0, -1) : historia();  // przy „Kontynuuj” tekst idzie osobno
  const odp = dalej || { role: "assistant", content: "" };
  const wczesniej = dalej ? bezWariantow(dalej.meta) : null;
  Object.assign(odp, { trwa: true, blad: null, myslStart: null, myslCzas: null, myslenie: undefined });  // 6.5a.6: „Kontynuuj” myśli od nowa
  if (!dalej) stan.rozmowa.push(odp);
  if (typeof naPoczatekOdpowiedzi === "function") naPoczatekOdpowiedzi(odp); // glos.js: czytanie w trakcie pisania
  let zakoncz;
  stan.przerwijCzekanie = false;
  stan.koniecGenerowania = new Promise((r) => { zakoncz = r; });
  ustawGenerowanie(true);
  renderuj();
  przewin(true);
  try {
    if (!dalej) await streszczJesliTrzeba(odp, wiadomosci);
    const r = await czekajNaKarte(async () => {  // D123: czat zabrany przez Studio wraca, a my czekamy
      const r = await fetch("/api/czat", {
        method: "POST",
        headers: { "Content-Type": "application/json", ...NAGLOWEK_CZATAI },
        body: JSON.stringify({ wiadomosci, parametry: stan.parametry, rodzaj: stan.rodzaj,
          streszczenie: stan.streszczenie, streszczono: stan.streszczono, kontynuacja: dalej ? dalej.content : "",
          folder: folderCzatu() }),
      });
      if (!r.ok) {
        let dane = null;
        try { dane = await r.json(); } catch { /* brak treści */ }
        throw bladApi(dane, r.status);
      }
      return r;
    }, { pokaz: (t) => { odp.uwaga = t || null; renderuj(); }, anulowane: () => stan.przerwijCzekanie });
    await czytajSSE(r.body, (typ, dane) => {
      if (typ === "start" && (dane.usuniete || dane.pominiete_obrazy)) {
        odp.uwaga = [dane.pominiete_obrazy && `Najstarsze obrazy lub nagrania (${dane.pominiete_obrazy}) nie zmieściły się w kontekście - model widzi je jako „[obraz]” / „[nagranie]”.`,
          dane.usuniete && `Najstarsze wiadomości (${dane.usuniete}) nie zmieściły się w kontekście modelu i zostały pominięte.`]
          .filter(Boolean).join(" ");
        renderuj();
      } else if (typ === "mysl") {  // 6.5a.6: tok myślenia przed odpowiedzią
        const pierwsza = !odp.myslStart;
        if (pierwsza) Object.assign(odp, { myslStart: Date.now(), myslenie: "", myslCzas: null });
        odp.myslenie += dane;
        if (pierwsza || !odp._mysl?.isConnected) renderuj();
        else odp._mysl.textContent = odp.myslenie.trim();
      } else if (typ === "token") {
        if (odp.myslStart && odp.myslCzas == null) {  // koniec myślenia: nagłówek z czasem zamiast „Myśli…”
          odp.myslCzas = Math.round((Date.now() - odp.myslStart) / 1000);
          renderuj();
        }
        odp.content += dane;
        odswiezStrumien(odp);
        if (typeof naTokenie === "function") naTokenie(dane);
      } else if (typ === "zrodla") {  // D73: fragmenty których plików model dostał
        odp.zrodla = dane.zrodla;
      } else if (typ === "zgoda") {
        odp.zgoda = dane;
        renderuj();
        przewin(true);
      } else if (typ === "media_postep") {  // D92: tworzenie obrazu albo utworu w odpowiedzi
        odp.mediaPostep = dane;
        renderuj();
      } else if (typ === "media") {
        odp.mediaPostep = null;
        (odp.media ||= []).push(dane);
        renderuj();
        przewin();
      } else if (typ === "krok") {
        odp.zgoda = null;
        (odp.kroki ||= []).push(dane);
        renderuj();
        przewin();
      } else if (typ === "koniec") {
        odp.meta = { warianty: odp.meta?.warianty, wybrany: odp.meta?.wybrany,  // „Kontynuuj” zachowuje warianty
          tokeny: dane.tokeny + (wczesniej?.tokeny || 0), tok_s: dane.tok_s, czas: dane.czas + (wczesniej?.czas || 0),
          przerwano: dane.przerwano, ucieto: dane.ucieto, model: stan.silnik.model_id, kroki: odp.kroki, zrodla: odp.zrodla,
          media: odp.media, ...(dane.zmyslone_linki?.length ? { zmyslone_linki: dane.zmyslone_linki } : {}),  // D104
          ...(dane.linki?.length ? { linki: dane.linki } : {}),  // D105: linki z wyników wyszukiwania
          ...(odp.myslenie ?? wczesniej?.myslenie
            ? { myslenie: odp.myslenie ?? wczesniej.myslenie, mysl_czas: odp.myslStart ? odp.myslCzas ?? Math.round((Date.now() - odp.myslStart) / 1000) : wczesniej?.mysl_czas }
            : {}) };
      } else if (typ === "blad") {
        odp.blad = dane.komunikat;
      }
    });
  } catch (e) {
    odp.blad = e.message === "Failed to fetch" ? "Brak połączenia z serwerem CzatAI." : e.message;
  } finally {
    clearTimeout(odswiezenieStrumienia);
    odswiezenieStrumienia = null;
    odp.trwa = false;
    odp.zgoda = null;
    odp.mediaPostep = null;
    odp.content = bezDidaskaliow(odp.content);  // D79: zapis, kopiowanie i czytanie bez „(śmieje się)”
    if (!odp.blad) odp.uwaga = ostrzezenieOZapisie(odp) || odp.uwaga;
    if (poprzednia) dolaczWarianty(odp, poprzednia);
    if (dalej && odp.meta?.warianty) odp.meta.warianty[odp.meta.wybrany] = { content: odp.content, meta: bezWariantow(odp.meta) };
    ustawGenerowanie(false);
    renderuj();
    policzTokeny();
    await zapiszRozmowe();
    zakoncz();
    if (stan.edycja === null) el.pole.focus();
    if (typeof poOdpowiedzi === "function") poOdpowiedzi(odp); // glos.js: automatyczne czytanie
  }
}

/** D66: gdy rozmowa przestaje się mieścić w kontekście, model najpierw streszcza jej najstarszą część. */
async function streszczJesliTrzeba(odp, wiadomosci) {
  // status tylko wtedy, gdy serwer naprawdę streszcza (sprawdzenie, czy trzeba, trwa ułamek sekundy)
  const status = setTimeout(() => {
    odp.uwaga = "Streszczam wcześniejszą część rozmowy, żeby zmieściła się w pamięci modelu…";
    renderuj();
  }, 400);
  try {
    const r = await api("/api/czat/streszczenie", { method: "POST", body: JSON.stringify({ wiadomosci,
      parametry: stan.parametry, rodzaj: stan.rodzaj, streszczenie: stan.streszczenie, streszczono: stan.streszczono,
      folder: folderCzatu() }) });
    if (r.potrzebne) {
      ustawStreszczenie(r.streszczenie, r.streszczono);
      await zapiszRozmowe();
    }
    odp.uwaga = null;
  } catch (e) {
    if (/przerwano/i.test(e.message)) throw e;  // Stop w trakcie streszczania kończy całą odpowiedź
    odp.uwaga = `Nie udało się streścić rozmowy (${e.message}). Najstarsze wiadomości zostaną pominięte.`;
  } finally {
    clearTimeout(status);
    renderuj();
  }
}

async function wyslij() {
  const tekst = el.pole.value.trim();
  if ((!tekst && !stan.zalaczniki?.length && !stan.nagrania?.length) || stan.generuje || (!modelGotowy() && !czatWroci())) return;
  el.pole.value = "";
  autoRozmiar();
  const obrazy = typeof pobierzZalaczniki === "function" ? pobierzZalaczniki() : [];  // obrazy.js (D76)
  const nagrania = typeof pobierzNagrania === "function" ? pobierzNagrania() : [];  // nagrania.js (D94)
  const meta = { ...(obrazy.length ? { obrazy } : {}), ...(nagrania.length ? { nagrania } : {}) };
  stan.rozmowa.push(Object.keys(meta).length ? { role: "user", content: tekst, meta } : { role: "user", content: tekst });
  if (stan.rozmowaId === null) await utworzRozmowe();
  await generujOdpowiedz();
}

async function ponow() {
  if (stan.generuje) return;
  const ostatnia = stan.rozmowa[stan.rozmowa.length - 1];
  const poprzednia = ostatnia && ostatnia.role === "assistant" && ostatnia.content ? ostatnia : null;
  if (ostatnia && ostatnia.role === "assistant") stan.rozmowa.pop();
  if (stan.rozmowa.length) await generujOdpowiedz(poprzednia);
}

/** D72: fakt z wiadomości użytkownika do notatki „O mnie” - po jego poprawieniu i potwierdzeniu.
    Model sam tego nie proponuje: pomiar na Bieliku 7B wychwycił 1 z 4 faktów. */
async function zapamietaj(w) {
  const pole = nowy("textarea", "pole-zapamietaj");
  pole.value = w.content.trim().slice(0, 1000);
  pole.rows = 3;
  pole.setAttribute("aria-label", "Co zapamiętać");
  setTimeout(() => pole.focus());
  const tak = await potwierdz({ tytul: "Zapamiętać w „O mnie”?", tak: "Zapamiętaj", ikona: IKONA.zapamietaj, szczegoly: pole,
    tekst: "Model zobaczy to we wszystkich rozmowach. Skróć tekst do samego faktu, np. „Mam uczulenie na orzechy.”" });
  const fakt = pole.value.trim();
  if (!tak || !fakt) return;
  const o_mnie = [(stan.ustawienia?.o_mnie || "").trim(), fakt].filter(Boolean).join("\n");
  if (o_mnie.length > 4000) {
    pokazBaner("Notatka „O mnie” przekroczyłaby 4000 znaków. Skróć ją w Ustawieniach → O mnie.");
    return;
  }
  try {
    const u = await api("/api/ustawienia", { method: "PUT", body: JSON.stringify({ o_mnie }) });
    poZmianieUstawien(u);
    if (typeof wypelnijUstawienia === "function") wypelnijUstawienia(u);  // ustawienia.js: pole „O mnie”
    pokazBaner("Zapamiętano w „O mnie” (Ustawienia). Model zobaczy to od następnej odpowiedzi.", true);
  } catch (e) {
    pokazBaner(`Nie udało się zapamiętać: ${e.message}`);
  }
}

/** D113: model proponuje trwałe fakty z całej rozmowy; użytkownik odznacza zbędne, poprawia i zapisuje w „O mnie”. */
async function zapamietajZRozmowy(rozmowaId) {
  if (rozmowaId == null) return;
  if (!modelGotowy() || stan.generuje) {
    pokazBaner("Propozycje faktów przygotowuje model czatu – załaduj go i poczekaj na koniec odpowiedzi.");
    return;
  }
  pokazBaner("Szukam w rozmowie faktów o Tobie…", true);
  let fakty;
  try {
    ({ fakty } = await api(`/api/rozmowy/${rozmowaId}/fakty`, { method: "POST" }));
  } catch (e) {
    pokazBaner(`Nie udało się przygotować propozycji: ${e.message}`);
    return;
  }
  pokazBaner("");
  if (!fakty.length) {
    pokazBaner("Model nie znalazł w tej rozmowie nowych faktów o Tobie.", true);
    return;
  }
  const lista = nowy("div", "lista-faktow");
  const wiersze = fakty.map((f, i) => {
    const wiersz = nowy("label", "fakt");
    const pole = Object.assign(nowy("input"), { type: "checkbox", checked: true });
    const tekst = Object.assign(nowy("input", "pole-tekstu"), { value: f, maxLength: 300 });
    pole.setAttribute("aria-label", `Zapamiętać fakt ${i + 1}`);
    tekst.setAttribute("aria-label", `Treść faktu ${i + 1}`);
    wiersz.append(pole, tekst);
    lista.append(wiersz);
    return { pole, tekst };
  });
  const tak = await potwierdz({ tytul: "Co zapamiętać z tej rozmowy?", tak: "Zapamiętaj zaznaczone", ikona: IKONA.zapamietaj,
    szczegoly: lista, tekst: "Model znalazł fakty o Tobie. Odznacz zbędne, popraw treść i zapisz – model zobaczy je we wszystkich rozmowach." });
  const wybrane = wiersze.filter((w) => w.pole.checked).map((w) => w.tekst.value.trim()).filter(Boolean);
  if (!tak || !wybrane.length) return;
  const o_mnie = [(stan.ustawienia?.o_mnie || "").trim(), ...wybrane].filter(Boolean).join("\n");
  if (o_mnie.length > 4000) {
    pokazBaner("Notatka „O mnie” przekroczyłaby 4000 znaków. Skróć ją w Ustawieniach → O mnie.");
    return;
  }
  try {
    const u = await api("/api/ustawienia", { method: "PUT", body: JSON.stringify({ o_mnie }) });
    poZmianieUstawien(u);
    if (typeof wypelnijUstawienia === "function") wypelnijUstawienia(u);
    pokazBaner(`Zapamiętano w „O mnie”: ${wybrane.length}. Model zobaczy to od następnej odpowiedzi.`, true);
  } catch (e) {
    pokazBaner(`Nie udało się zapamiętać: ${e.message}`);
  }
}
$("przycisk-faktow").addEventListener("click", () => zapamietajZRozmowy(stan.rozmowaId));

/** D70: model dopisuje ciąg dalszy ostatniej, uciętej odpowiedzi. */
async function kontynuuj() {
  const ostatnia = stan.rozmowa[stan.rozmowa.length - 1];
  if (stan.generuje || ostatnia?.role !== "assistant" || !ostatnia.content) return;
  await generujOdpowiedz(null, ostatnia);
}

async function zapiszEdycje(i, tekst) {
  tekst = tekst.trim();
  if (!tekst || stan.generuje) return;
  // D78 (zamiast P5): edycja to nowa wersja wiadomości; poprzednia zostaje razem ze swoim dalszym ciągiem rozmowy
  const stara = stan.rozmowa[i];
  const obrazy = stara?.meta?.obrazy, nagrania = stara?.meta?.nagrania;  // D76, D94: edycja zmienia tekst, załączniki zostają
  const nowa = { ...(obrazy?.length ? { obrazy } : {}), ...(nagrania?.length ? { nagrania } : {}) };
  const warianty = [...zDalszymCiagiem(stara, i), { content: tekst, meta: nowa }].slice(-MAKS_WARIANTOW);
  stan.rozmowa = stan.rozmowa.slice(0, i);
  if (i < stan.streszczono) ustawStreszczenie("", 0);  // D66: streszczenie opisywało zmienioną część
  stan.rozmowa.push({ role: "user", content: tekst, meta: { ...nowa, warianty, wybrany: warianty.length - 1 } });
  stan.edycja = null;
  if (stan.silnik.stan === "gotowy") {
    await generujOdpowiedz();
  } else {
    renderuj();
    await zapiszRozmowe();
  }
}

async function zatrzymaj() {
  stan.przerwijCzekanie = true;  // D123: Stop kończy też czekanie na kartę
  if (!stan.generuje && !stan.silnik.cykliczne?.trwa) return;  // D114: Stop przerywa też zadanie cykliczne
  try { await api("/api/czat/stop", { method: "POST" }); } catch { /* strumień i tak się zakończy */ }
}

async function zakonczGenerowanie() {
  if (typeof zatrzymajCzytanie === "function") zatrzymajCzytanie(); // glos.js
  if (stan.generuje) {
    await zatrzymaj();
    await stan.koniecGenerowania;
  }
}

async function nowaRozmowa() {
  await zakonczGenerowanie();
  const u = stan.ustawienia || {};
  stan.rozmowa = [];
  stan.rozmowaId = null;
  stan.model = null;
  stan.edycja = null;
  stan.prompt = u.prompt ?? "";
  stan.parametry = { ...(u.parametry || {}) };
  zastosujZalecane();
  stan.streszczenie = "";
  stan.streszczono = 0;
  stan.folder = "";
  stan.pliki = false;
  if (typeof odswiezPanelPlikow === "function") odswiezPanelPlikow();  // pliki.js
  ustawTytul("");
  location.hash = "#czat";
  renderuj();
  pokazPrompt();
  wypelnijPanelParametrow();
  renderujListeRozmow();
  policzTokeny();
  el.pole.focus();
}

// --- historia rozmów (zapis w bazie) ---

/** Wiadomości do zapisu: bez pól widoku i bez pustych, nieudanych odpowiedzi. */
function wiadomosciDoZapisu() {
  return stan.rozmowa
    .filter((w) => !w.trwa && (w.role === "user" || w.content))
    .map((w) => ({ role: w.role, content: w.content, meta: w.meta || {} }));
}

async function utworzRozmowe() {
  try {
    const r = await api("/api/rozmowy", {
      method: "POST",
      body: JSON.stringify({ model: stan.silnik.model_id, prompt: stan.prompt, parametry: stan.parametry,
        rodzaj: stan.rodzaj, wiadomosci: wiadomosciDoZapisu() }),
    });
    stan.rozmowaId = r.id;
    stan.model = r.model;
    ustawTytul(r.tytul);
    await odswiezListeRozmow();
  } catch (e) {
    pokazBaner(`Nie udało się zapisać rozmowy: ${e.message}`);
  }
}

async function zapiszRozmowe(dodatkowe = {}) {
  if (stan.rozmowaId === null) return;
  try {
    await api(`/api/rozmowy/${stan.rozmowaId}`, {
      method: "PUT",
      body: JSON.stringify({ wiadomosci: wiadomosciDoZapisu(), model: stan.silnik.model_id || stan.model,
        prompt: stan.prompt, parametry: stan.parametry, rodzaj: stan.rodzaj,
        streszczenie: stan.streszczenie, streszczono: stan.streszczono, folder: stan.folder, pliki: stan.pliki, ...dodatkowe }),
    });
    await odswiezListeRozmow();
  } catch (e) {
    pokazBaner(`Nie udało się zapisać rozmowy: ${e.message}`);
  }
}

let zapisUstawienRozmowy = null;
/** Prompt i parametry zapisujemy z opóźnieniem (suwaki zmieniają się wiele razy na sekundę). */
function zapiszUstawieniaRozmowy() {
  clearTimeout(zapisUstawienRozmowy);
  if (stan.rozmowaId === null) return;
  // adres i treść z chwili zmiany - po przełączeniu rozmowy w ciągu 600 ms zapis trafia do tej, którą zmieniono
  const adres = `/api/rozmowy/${stan.rozmowaId}`;
  const tresc = JSON.stringify({ prompt: stan.prompt, parametry: stan.parametry, rodzaj: stan.rodzaj,
    streszczenie: stan.streszczenie, streszczono: stan.streszczono, folder: stan.folder, pliki: stan.pliki });
  zapisUstawienRozmowy = setTimeout(async () => {
    try {
      await api(adres, { method: "PUT", body: tresc });
    } catch { /* ponowimy przy następnym zapisie rozmowy */ }
  }, 600);
}

async function otworzRozmowe(id) {
  if (id === stan.rozmowaId) { location.hash = "#czat"; return; }
  await zakonczGenerowanie();
  let r;
  try {
    r = await api(`/api/rozmowy/${id}`);
  } catch (e) {
    pokazBaner(e.message);
    return;
  }
  stan.rozmowaId = r.id;
  stan.model = r.model;
  const naLiscie = stan.rozmowy.find((x) => x.id === r.id);
  if (naLiscie) naLiscie.nowa = 0;  // serwer zdjął oznaczenie przy otwarciu (D114)
  stan.rozmowa = r.wiadomosci.map((w) => ({ role: w.role, content: w.content, meta: w.meta }));
  stan.prompt = r.prompt;
  stan.parametry = { ...(stan.ustawienia?.domyslne_parametry || {}), ...r.parametry };
  stan.parametryZ = null;  // zapisana rozmowa ma własne parametry
  stan.rodzaj = r.rodzaj || "";
  el.rodzaj.value = stan.rodzaj;
  stan.streszczenie = r.streszczenie || "";
  stan.streszczono = r.streszczono || 0;
  stan.folder = r.folder || "";
  stan.pliki = Boolean(r.pliki);
  if (typeof odswiezPanelPlikow === "function") odswiezPanelPlikow();  // pliki.js
  stan.edycja = null;
  ustawTytul(r.tytul);
  location.hash = "#czat";
  renderuj();
  przewin(true);
  pokazPrompt();
  wypelnijPanelParametrow();
  renderujListeRozmow();
  policzTokeny();
  const zaladowany = stan.silnik.model_id;
  if (r.model && zaladowany && r.model !== zaladowany) {
    pokazBaner(`Ta rozmowa była prowadzona z modelem ${r.model}. Teraz załadowany jest ${zaladowany}.`, true);
  }
}

let szukanieRozmow = null;
async function odswiezListeRozmow() {
  const fraza = el.szukajRozmow.value.trim();
  try {
    stan.rozmowy = await api(`/api/rozmowy${fraza ? `?szukaj=${encodeURIComponent(fraza)}` : ""}`);
  } catch {
    return; // lista zostaje jak była
  }
  renderujListeRozmow();
}

function grupaDaty(iso) {
  const dzien = 24 * 3600 * 1000;
  const poczatekDnia = new Date(); poczatekDnia.setHours(0, 0, 0, 0);
  const data = new Date(iso);
  if (data >= poczatekDnia) return "Dziś";
  if (data >= poczatekDnia - dzien) return "Wczoraj";
  if (data >= poczatekDnia - 7 * dzien) return "Ostatnie 7 dni";
  if (data >= poczatekDnia - 30 * dzien) return "Ostatnie 30 dni";
  return "Starsze";
}

// 6.5a.5: zwinięte grupy listy (foldery domyślnie rozwinięte, archiwum zwinięte) - pamiętane w tej przeglądarce
let zwinieteGrupy = {};
try { zwinieteGrupy = JSON.parse(localStorage.getItem("czatai.zwiniete")) || {}; } catch { /* domyślne */ }

function grupaListy(nazwa) {
  const g = document.createElement("div");
  g.className = "grupa";
  g.textContent = nazwa;
  return g;
}

function grupaZwijana(klucz, nazwa, rozmowy) {
  const zwinieta = zwinieteGrupy[klucz] ?? klucz === "archiwum";
  const g = document.createElement("button");
  g.type = "button";
  g.className = "grupa grupa-zwijana";
  g.setAttribute("aria-expanded", String(!zwinieta));
  g.textContent = `${nazwa} (${rozmowy.length})`;
  g.addEventListener("click", () => {
    zwinieteGrupy[klucz] = !zwinieta;
    try { localStorage.setItem("czatai.zwiniete", JSON.stringify(zwinieteGrupy)); } catch { /* tylko wygoda */ }
    renderujListeRozmow();
  });
  return zwinieta ? [g] : [g, ...rozmowy.map(pozycjaRozmowy)];
}

function renderujListeRozmow() {
  const szukanie = Boolean(el.szukajRozmow.value.trim());
  if (!stan.rozmowy.length) {
    const p = document.createElement("p");
    p.className = "pusto";
    p.textContent = szukanie ? "Nic nie znaleziono." : "Tu pojawią się Twoje rozmowy.";
    el.listaRozmow.replaceChildren(p);
    return;
  }
  // wyszukiwanie: płaska lista po dacie, razem z archiwum; bez niego: Przypięte, foldery, daty, Archiwum (6.5a.5)
  const elementy = [];
  const czynne = stan.rozmowy.filter((r) => szukanie || !r.archiwum);
  const przypiete = szukanie ? [] : czynne.filter((r) => r.przypieta);
  const wFolderach = szukanie ? [] : czynne.filter((r) => !r.przypieta && r.grupa);
  if (przypiete.length) elementy.push(grupaListy("Przypięte"), ...przypiete.map(pozycjaRozmowy));
  for (const nazwa of [...new Set(wFolderach.map((r) => r.grupa))].sort((x, y) => x.localeCompare(y, "pl"))) {
    elementy.push(...grupaZwijana(`folder:${nazwa}`, nazwa, wFolderach.filter((r) => r.grupa === nazwa)));
  }
  let grupa = null;
  for (const r of czynne.filter((x) => !przypiete.includes(x) && !wFolderach.includes(x))) {
    const nazwa = grupaDaty(r.zmieniono);
    if (nazwa !== grupa) {
      grupa = nazwa;
      elementy.push(grupaListy(nazwa));
    }
    elementy.push(pozycjaRozmowy(r));
  }
  const archiwum = szukanie ? [] : stan.rozmowy.filter((r) => r.archiwum);
  if (archiwum.length) elementy.push(...grupaZwijana("archiwum", "Archiwum", archiwum));
  el.listaRozmow.replaceChildren(...elementy);
}

const IKONA_ROZMOWY = {
  przypnij: '<svg class="i" viewBox="0 0 24 24" aria-hidden="true"><path d="M9 4h6l-1 6 3 3H7l3-3zM12 13v7"/></svg>',
  wiecej: '<svg class="i" viewBox="0 0 24 24" aria-hidden="true"><path d="M5 12h.01M12 12h.01M19 12h.01" stroke-width="3" stroke-linecap="round"/></svg>',
};

async function zmienPorzadek(r, zmiany) {
  try {
    await api(`/api/rozmowy/${r.id}`, { method: "PUT", body: JSON.stringify(zmiany) });
  } catch (e) {
    pokazBaner(e.message);
  }
  await odswiezListeRozmow();
}

function pozycjaMenu(tekst, akcja, etykieta) {
  const b = document.createElement("button");
  b.type = "button";
  b.className = "pozycja-porownania";
  b.textContent = tekst;
  if (etykieta) b.setAttribute("aria-label", etykieta);
  b.addEventListener("click", akcja);
  return b;
}

/** Wybór folderu w tym samym menu: istniejące foldery, „Bez folderu” i pole na nowy (Enter zatwierdza). */
function wyborFolderu(r, lista) {
  const foldery = [...new Set(stan.rozmowy.map((x) => x.grupa).filter((g) => g && g !== r.grupa))]
    .sort((x, y) => x.localeCompare(y, "pl"));
  const pole = document.createElement("input");
  pole.className = "pole-tekstu";
  pole.maxLength = 40;
  pole.placeholder = "Nowy folder (Enter)";
  pole.setAttribute("aria-label", "Nazwa nowego folderu");
  pole.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && pole.value.trim()) { e.preventDefault(); zmienPorzadek(r, { grupa: pole.value.trim() }); }
  });
  lista.replaceChildren(
    ...(r.grupa ? [pozycjaMenu("Bez folderu", () => zmienPorzadek(r, { grupa: "" }))] : []),
    ...foldery.map((nazwa) => pozycjaMenu(nazwa, () => zmienPorzadek(r, { grupa: nazwa }))),
    pole);
  pole.focus();
}

function pozycjaRozmowy(r) {
  const wiersz = document.createElement("div");
  wiersz.className = "pozycja-rozmowy" + (r.id === stan.rozmowaId ? " pozycja-on" : "");
  const link = document.createElement("a");
  link.className = "rozmowa";
  link.href = "#czat";
  link.textContent = r.tytul;
  link.title = r.model ? `${r.tytul}\nModel: ${r.model}` : r.tytul;
  if (r.nowa) {  // D114: wynik zadania cyklicznego, jeszcze nieotwarty
    link.prepend(nowy("span", "kropka-nowa"));
    link.setAttribute("aria-label", `${r.tytul} (nowy wynik)`);
  }
  if (r.id === stan.rozmowaId) link.setAttribute("aria-current", "page");
  link.addEventListener("click", (e) => { e.preventDefault(); otworzRozmowe(r.id); });
  wiersz.append(link);
  if (r.fragment) {
    const f = document.createElement("span");
    f.className = "fragment";
    // fragment z bazy: zaznaczenie trafienia w nawiasach [ ] zamieniamy na <mark> (tekst wstawiany bezpiecznie)
    for (const [i, czesc] of r.fragment.split(/\[|\]/).entries()) {
      if (i % 2) { const m = document.createElement("mark"); m.textContent = czesc; f.append(m); }
      else f.append(document.createTextNode(czesc));
    }
    wiersz.append(f);
  }
  const akcje = document.createElement("span");
  akcje.className = "akcje-rozmowy";
  const przypnij = przyciskRozmowy(IKONA_ROZMOWY.przypnij, `${r.przypieta ? "Odepnij" : "Przypnij"}: ${r.tytul}`,
    () => zmienPorzadek(r, { przypieta: !r.przypieta }));
  przypnij.setAttribute("aria-pressed", String(Boolean(r.przypieta)));
  // 6.5a.5: pozostałe akcje w jednym menu (wygląd i zamykanie kliknięciem obok - jak menu „Porównaj z…”, porownanie.js)
  const menu = document.createElement("details");
  menu.className = "menu-porownania";
  const wiecej = document.createElement("summary");
  wiecej.className = "btn btn-g ib btn-male";
  wiecej.setAttribute("aria-label", `Więcej: ${r.tytul}`);
  wiecej.title = "Więcej";
  wiecej.innerHTML = IKONA_ROZMOWY.wiecej;
  const lista = document.createElement("div");
  lista.className = "lista-porownania";
  const pozycje = () => [
    pozycjaMenu("Zmień nazwę", () => zmienNazwe(r, wiersz), `Zmień nazwę: ${r.tytul}`),
    pozycjaMenu("Przenieś do folderu…", () => wyborFolderu(r, lista)),
    pozycjaMenu(r.archiwum ? "Przywróć z archiwum" : "Archiwizuj", () => zmienPorzadek(r, { archiwum: !r.archiwum })),
    pozycjaMenu("Co zapamiętać z tej rozmowy?", () => { menu.open = false; zapamietajZRozmowy(r.id); }),  // D113
    ...[["md", "Eksportuj: Markdown (.md)"], ["html", "Eksportuj: strona HTML"], ["json", "Eksportuj: JSON (do importu)"]]
      .map(([format, nazwa]) => {
        const eksport = document.createElement("a");
        eksport.className = "pozycja-porownania";
        eksport.href = `/api/rozmowy/${r.id}/eksport?format=${format}`;
        eksport.setAttribute("download", "");
        eksport.textContent = nazwa;
        eksport.addEventListener("click", () => { menu.open = false; });
        return eksport;
      }),
    pozycjaMenu("Usuń", () => { menu.open = false; usunRozmowe(r); }, `Usuń: ${r.tytul}`),
  ];
  lista.replaceChildren(...pozycje());
  menu.addEventListener("toggle", () => {
    if (!menu.open) { lista.replaceChildren(...pozycje()); return; }  // po wyborze folderu wraca pełne menu
    // przy dole listy menu otwiera się w górę, żeby nie chowało się pod krawędzią panelu
    const okno = el.listaRozmow.getBoundingClientRect(), miejsce = wiersz.getBoundingClientRect();
    const podSpodem = okno.bottom - miejsce.bottom;
    lista.classList.toggle("w-gore", podSpodem < lista.offsetHeight && miejsce.top - okno.top > podSpodem);
  });
  menu.append(wiecej, lista);
  akcje.append(przypnij, menu);
  wiersz.append(akcje);
  return wiersz;
}

function przyciskRozmowy(ikona, etykieta, akcja) {
  const b = document.createElement("button");
  b.type = "button";
  b.className = "btn btn-g ib btn-male";
  b.innerHTML = ikona;
  b.setAttribute("aria-label", etykieta);
  b.title = etykieta.split(":")[0];
  b.addEventListener("click", akcja);
  return b;
}

function zmienNazwe(r, wiersz) {
  const pole = document.createElement("input");
  pole.className = "pole-tekstu pole-nazwy";
  pole.value = r.tytul;
  pole.maxLength = 200;
  pole.setAttribute("aria-label", "Nowa nazwa rozmowy");
  wiersz.replaceChildren(pole);
  pole.focus();
  pole.select();
  let zakonczone = false;
  const zapisz = async (zatwierdz) => {
    if (zakonczone) return;
    zakonczone = true;
    const nazwa = pole.value.trim();
    if (zatwierdz && nazwa && nazwa !== r.tytul) {
      try {
        await api(`/api/rozmowy/${r.id}`, { method: "PUT", body: JSON.stringify({ tytul: nazwa }) });
        if (r.id === stan.rozmowaId) ustawTytul(nazwa);
      } catch (e) {
        pokazBaner(e.message);
      }
    }
    await odswiezListeRozmow();
  };
  pole.addEventListener("keydown", (e) => {
    if (e.key === "Enter") { e.preventDefault(); zapisz(true); }
    if (e.key === "Escape") { e.stopPropagation(); zapisz(false); }
  });
  pole.addEventListener("blur", () => zapisz(true));
}

async function usunRozmowe(r) {
  const tak = await potwierdz({
    tytul: `Usunąć rozmowę „${r.tytul}”?`,
    tekst: "Rozmowa zostanie trwale usunięta z tego komputera. Jeśli chcesz ją zachować, najpierw wyeksportuj ją do pliku .md.",
    tak: "Usuń",
    niebezpieczne: true,
  });
  if (!tak) return;
  try {
    await api(`/api/rozmowy/${r.id}`, { method: "DELETE" });
  } catch (e) {
    pokazBaner(e.message);
    return;
  }
  if (r.id === stan.rozmowaId) await nowaRozmowa();
  await odswiezListeRozmow();
}

el.szukajRozmow.addEventListener("input", () => {
  clearTimeout(szukanieRozmow);
  szukanieRozmow = setTimeout(odswiezListeRozmow, 250);
});

// --- licznik tokenów ---

let licznikTimer = null;
let licznikNr = 0;
function policzTokeny() {
  clearTimeout(licznikTimer);
  licznikTimer = setTimeout(async () => {
    const s = stan.silnik;
    if (s.stan !== "gotowy" && s.stan !== "generuje") { el.licznik.textContent = ""; return; }
    const wiadomosci = historia().filter((w) => w.content);
    const szkic = el.pole.value.trim();
    if (szkic) wiadomosci.push({ role: "user", content: szkic });
    const nr = ++licznikNr;
    try {
      const { tokeny, kontekst } = await api("/api/tokeny", { method: "POST", body: JSON.stringify({ wiadomosci, rodzaj: stan.rodzaj,
        streszczenie: stan.streszczenie, streszczono: stan.streszczono }) });
      if (nr !== licznikNr || tokeny == null) return;
      el.licznik.textContent = `${fmt(tokeny)} / ${fmt(kontekst)}`;
      el.tekstKontekst.textContent = `${fmt(tokeny)} / ${fmt(kontekst)}`;
      const przepelnienie = tokeny + Math.min(ZAPAS_NA_ODPOWIEDZ, kontekst / 2) > kontekst;
      el.licznik.classList.toggle("ostrzezenie", przepelnienie);
      el.licznik.title = przepelnienie
        ? "Kontekst jest prawie pełny: najstarsze wiadomości zostaną pominięte."
        : "Tokeny kontekstu: rozmowa i wpisywana wiadomość";
    } catch { /* licznik jest pomocniczy */ }
  }, 300);
}

// --- silnik i modele ---

/** Lista zainstalowanych modeli; zwraca pełną odpowiedź API (używa jej też ekran Modele). */
async function wczytajModele() {
  let dane = { modele: [] };
  try {
    dane = await api("/api/modele");
  } catch {
    /* lista zostaje pusta */
  }
  stan.modele = dane.modele.filter((m) => m.kompletny);
  const poprzedni = el.wyborModelu.value || stan.silnik.model_id;
  el.wyborModelu.replaceChildren();
  if (!stan.modele.length) {
    el.wyborModelu.append(new Option("Brak zainstalowanych modeli", ""));
  }
  for (const m of stan.modele) {
    // w liście sama nazwa modelu (autor w dymku) - pełny identyfikator nie mieścił się w nagłówku
    const opcja = new Option(`${m.id.split("/").pop()} · ${m.format === "gguf" ? `GGUF ${m.kwantyzacja_pliku || ""}`.trim() : `${gb(m.rozmiar)} GB`}`, m.id);
    opcja.title = m.id;
    el.wyborModelu.append(opcja);
  }
  if (stan.modele.some((m) => m.id === poprzedni)) el.wyborModelu.value = poprzedni;
  odswiezNazweModelu();
  aktualizujKontrolki();
  return dane;
}

function aktualizujKontrolki() {
  const s = stan.silnik;
  const wybrany = el.wyborModelu.value;
  const zaladowany = (s.stan === "gotowy" || s.stan === "generuje") && s.model_id === wybrany;

  if (!el.ladowanie.dataset.czeka) {  // „Anuluj czekanie” (czekajNaKarte) zostaje do końca czekania
    el.ladowanie.textContent = s.stan === "laduje" ? "Ładowanie…" : zaladowany ? "Wyładuj" : "Załaduj";
    el.ladowanie.disabled = s.stan === "laduje" || stan.generuje || !wybrany;
  }
  el.wyborModelu.disabled = s.stan === "laduje" || stan.generuje;
  el.kwantyzacja.disabled = s.stan === "laduje" || stan.generuje || zaladowany;

  const gotowy = s.stan === "gotowy" || s.stan === "generuje";
  const wroci = !gotowy && czatWroci();  // D123: czat oddał kartę Studio - nie „Najpierw załaduj model”
  el.pole.disabled = !gotowy && !wroci;
  el.pole.placeholder = gotowy ? "Napisz wiadomość…" : wroci ? opisPowrotuCzatu()
    : s.stan === "laduje" ? "Ładowanie modelu…" : "Najpierw załaduj model";
  el.wyslij.disabled = (s.stan !== "gotowy" && !wroci) || stan.generuje;
  if (typeof odswiezSpinacz === "function") odswiezSpinacz();  // obrazy.js (D76)

  $("znajdz-pierwszy").hidden = stan.modele.length > 0;
  if (!stan.modele.length) {
    el.powitanieKrok.textContent = "Nie masz jeszcze zainstalowanego modelu. Znajdź go na Hugging Face i zainstaluj jednym przyciskiem.";
  } else if (!gotowy) {
    el.powitanieKrok.textContent = czatWroci() ? opisPowrotuCzatu()
      : s.stan === "laduje" ? "Ładuję model…" : "Wybierz model u góry i kliknij Załaduj.";
  } else {
    el.powitanieKrok.textContent = "Model jest gotowy. Napisz pierwszą wiadomość.";
  }
}

// ikona modelu w nagłówku: logo twórcy modelu bazowego (zapisane przy instalacji), bez niego monogram
function pokazIkoneModelu(id) {
  const ikona = document.querySelector(".ikona-modelu");
  if ((id || "") === ikona.dataset.model) return;
  ikona.dataset.model = id || "";
  const obraz = $("ikona-modelu-obraz"), monogram = $("ikona-modelu-monogram");
  obraz.hidden = monogram.hidden = true;
  if (!id) return;
  monogram.textContent = id.split("/").pop().replace(/[^A-Za-z0-9]/g, "").slice(0, 2).toUpperCase();
  obraz.onload = () => { if (ikona.dataset.model === id) obraz.hidden = false; };
  obraz.onerror = () => { if (ikona.dataset.model === id) monogram.hidden = false; };
  obraz.src = `api/modele/ikona?id=${encodeURIComponent(id)}`;
}

function zastosujStatus(s) {
  const poprzedni = stan.silnik;
  stan.silnik = s;

  const wRam = (!s.cuda ? "" : s.offload >= 1 ? " · w RAM" : s.offload > 0 ? " · częściowo w RAM" : "")
    + (s.kontekst_ograniczony ? ` · kontekst ${fmt(s.kontekst)}` : "")
    + (s.silnik === "llamacpp" ? " · llama.cpp" : "")
    + (s.warstwy?.[0] ? ` · ${s.warstwy[0]}/${s.warstwy[1]} warstw na karcie` : "");
  // dowód stanu: sumy SHA-256 sprawdzone przy instalacji
  const model = stan.modele.find((m) => m.id === s.model_id);
  const dowod = model?.zweryfikowano ? ` · zweryfikowano SHA-256 ${fmtDataKrotko(model.zweryfikowano)}` : "";
  const opis = {
    brak: "Brak modelu",
    laduje: "Ładowanie modelu…",
    gotowy: `gotowy · ${OPIS_KWANTYZACJI[s.kwantyzacja] || s.kwantyzacja || ""}${wRam}${dowod}`,
    generuje: s.cykliczne?.trwa ? `wykonuje zadanie „${s.cykliczne.trwa}”…` : "generuje…",  // D114
    blad: "Błąd ładowania",
  };
  el.stan.dataset.stan = s.stan;
  if (!stan.generuje) {  // D114: w trakcie zadania cyklicznego zamiast „Wyślij” jest Stop, który je przerywa
    el.stop.hidden = !s.cykliczne?.trwa;
    el.wyslij.hidden = Boolean(s.cykliczne?.trwa);
  }
  el.stanTekst.textContent = opis[s.stan] || s.stan;
  el.pasekLadowania.hidden = s.stan !== "laduje";
  document.querySelector(".ikona-modelu").title = el.stanTekst.textContent;
  el.stan.title = el.stanTekst.textContent;  // do 1320 px stan jest ucinany po 2 liniach
  // przy błędzie ładowania silnik nie zna już modelu - ikona tego, który próbowano załadować (przygaszona w CSS)
  pokazIkoneModelu(s.stan === "brak" ? null : s.model_id || (s.stan === "blad" ? el.wyborModelu.value : null));
  const ostatnia = [...stan.rozmowa].reverse().find((w) => w.role === "assistant" && w.meta?.tok_s);
  el.tekstSzybkosc.textContent = ostatnia ? `${String(ostatnia.meta.tok_s).replace(".", ",")} tok/s` : "–";
  if (s.stan !== "gotowy" && s.stan !== "generuje") el.tekstKontekst.textContent = "–";

  if (s.vram) {
    el.wskaznikVram.hidden = false;
    el.miernikVram.style.width = `${(100 * s.vram.uzyte) / s.vram.calkowite}%`;
    el.tekstVram.textContent = `${gb(s.vram.uzyte)} / ${gb(s.vram.calkowite)} GB`;
  }
  el.miernikRam.style.width = `${(100 * s.ram.uzyte) / s.ram.calkowite}%`;
  el.tekstRam.textContent = `${gb(s.ram.uzyte)} / ${gb(s.ram.calkowite)} GB`;

  // komunikaty o stanie silnika nie zasłaniają świeżych komunikatów po akcji użytkownika (banerStanu)
  if (stan.bladPolaczenia) banerStanu("Brak połączenia z serwerem CzatAI. Uruchom aplikację ponownie (start.bat).");
  else if (s.blad) banerStanu(s.blad);
  else if (s.karta?.blad) banerStanu(`Nie udało się przywrócić modelu czatu: ${s.karta.blad}`);
  else if (!s.cuda) banerStanu("Nie wykryto karty NVIDIA z CUDA: modele działają na procesorze, znacznie wolniej.", true);
  else if (s.ostrzezenie && (s.stan === "gotowy" || s.stan === "generuje")) banerStanu(s.ostrzezenie, true);
  else if (s.offload > 0 && (s.stan === "gotowy" || s.stan === "generuje")) {
    banerStanu((s.offload >= 1 ? "Model nie zmieścił się w pamięci karty graficznej i działa w RAM"
      : "Część modelu nie zmieściła się w pamięci karty graficznej i działa w RAM")
      + ", więc odpowiedzi będą bardzo wolne (nawet kilka sekund na słowo). Na tej karcie lepiej wybrać mniejszy model "
      + "(do ok. 4 B) albo zamknąć programy korzystające z karty i załadować model ponownie.", true);
  } else if (s.kontekst_ograniczony && (s.stan === "gotowy" || s.stan === "generuje")) {
    banerStanu(`Kontekst ograniczono do ${fmt(s.kontekst)} tokenów, żeby rozmowa zmieściła się w pamięci karty. `
      + "Przy dłuższych rozmowach najstarsze wiadomości będą pomijane.", true);
  } else banerStanu("");

  if (s.model_id && s.model_id !== poprzedni.model_id && stan.modele.some((m) => m.id === s.model_id)) {
    el.wyborModelu.value = s.model_id;
    odswiezNazweModelu();
    if (stan.rozmowaId === null && !stan.rozmowa.length) {  // D71: pusta nowa rozmowa - zalecenia nowego modelu
      stan.parametry = { ...(stan.ustawienia?.parametry || {}) };
      zastosujZalecane();
      wypelnijPanelParametrow();
    }
  }
  if (poprzedni.cykliczne && (s.cykliczne?.wykonano !== poprzedni.cykliczne.wykonano || s.cykliczne?.trwa !== poprzedni.cykliczne.trwa)) {
    if (s.cykliczne?.wykonano !== poprzedni.cykliczne.wykonano) odswiezListeRozmow();  // D114: wynik zadania
    if (typeof odswiezCykliczne === "function") odswiezCykliczne();  // cykliczne.js
  }
  aktualizujKontrolki();
  const terazGotowy = s.stan === "gotowy" && poprzedni.stan !== "gotowy" && poprzedni.stan !== "generuje";
  if (terazGotowy || s.kontekst !== poprzedni.kontekst) policzTokeny();
  if (terazGotowy && poprzedni.stan === "laduje") el.pole.focus();
  if (s.stan !== "gotowy" && s.stan !== "generuje") el.licznik.textContent = "";
}

async function odswiezStatus() {
  let s;
  try {
    s = await api("/api/silnik/status");
  } catch {
    stan.bladPolaczenia = true;
    banerDo = 0; // brak połączenia jest ważniejszy niż inne komunikaty
    banerStanu("Brak połączenia z serwerem CzatAI. Uruchom aplikację ponownie (start.bat).");
    return;
  }
  stan.bladPolaczenia = false;
  zastosujStatus(s); // błąd w interfejsie to nie brak połączenia - ma trafić do konsoli, nie do banera
}

async function przelaczModel() {
  const wybrany = el.wyborModelu.value;
  const s = stan.silnik;
  try {
    if (s.stan === "gotowy" && s.model_id === wybrany) {
      await api("/api/silnik/wyladuj", { method: "POST" });
    } else if (wybrany) {
      await czekajNaKarte(() => api("/api/silnik/zaladuj", {
        method: "POST",
        body: JSON.stringify({ model_id: wybrany, kwantyzacja: el.kwantyzacja.value,
          na_procesorze: typeof glosPotrzebny === "function" && glosPotrzebny() }), // D56: karta dla głosu
      }), { przycisk: el.ladowanie });
    }
  } catch (e) {
    if (!e.anulowano) pokazBaner(e.message);
    return;
  }
  await odswiezStatus();
}

// --- wygląd: motyw i akcent (D13) ---

const zapytanieJasny = matchMedia("(prefers-color-scheme: light)");

function zastosujWyglad(motyw, akcent) {
  const jasny = motyw === "jasny" || (motyw === "systemowy" && zapytanieJasny.matches);
  document.documentElement.dataset.motyw = jasny ? "jasny" : "ciemny";
  document.documentElement.dataset.akcent = akcent;
  $("hljs-motyw").href = jasny ? "lib/hljs-light.min.css" : "lib/hljs-dark.min.css";
  try { localStorage.setItem("czatai.wyglad", JSON.stringify({ motyw, akcent })); } catch { /* tylko pamięć podręczna */ }
}
zapytanieJasny.addEventListener("change", () => {
  if (stan.ustawienia?.motyw === "systemowy") zastosujWyglad("systemowy", stan.ustawienia.akcent);
});

// --- suwaki parametrów (wspólne dla panelu rozmowy i Ustawień) ---

const SUWAKI = [
  { klucz: "temperature", nazwa: "Temperatura", min: 0, max: 2, krok: 0.05, miejsca: 2,
    opis: "Wyżej = bardziej kreatywnie, niżej = bardziej przewidywalnie. 0 = zawsze ta sama odpowiedź.",
    pomoc: "Losowość doboru słów. 0 - zawsze najbardziej prawdopodobne słowa: odpowiedzi rzeczowe i powtarzalne (dobre do "
      + "faktów, kodu). 0,7 - zrównoważone. Powyżej 1 - bardziej kreatywne i zaskakujące, ale łatwiej o bzdury." },
  { klucz: "top_p", nazwa: "top_p", min: 0.05, max: 1, krok: 0.01, miejsca: 2,
    opis: "Model wybiera tylko spośród najbardziej prawdopodobnych słów, których łączne prawdopodobieństwo nie przekracza tej wartości.",
    pomoc: "Próbkowanie jądrowe: przed losowaniem model odrzuca mało prawdopodobne słowa i zostawia tylko te, które razem "
      + "dają podany odsetek prawdopodobieństwa. 0,9 - typowo; mniej - ostrożniej i spójniej; 1 - bez ograniczenia." },
  { klucz: "top_k", nazwa: "top_k", min: 0, max: 200, krok: 1, miejsca: 0,
    opis: "Ile najbardziej prawdopodobnych słów bierze pod uwagę (0 = bez ograniczenia).",
    pomoc: "Druga granica losowania: model wybiera najwyżej spośród K najbardziej prawdopodobnych słów. 40 - typowo; "
      + "mniej - bardziej przewidywalnie; 0 - bez ograniczenia (wtedy decyduje tylko top_p)." },
  { klucz: "max_new_tokens", nazwa: "max_new_tokens", min: 64, max: 4096, krok: 64, miejsca: 0,
    opis: "Najdłuższa odpowiedź w tokenach (ok. 0,75 słowa na token).",
    pomoc: "Limit długości jednej odpowiedzi - model przerwie po tylu tokenach. Ta liczba jest rezerwowana w kontekście, "
      + "więc wyższy limit zostawia mniej miejsca na historię rozmowy (starsze wiadomości mogą zostać pominięte)." },
  { klucz: "repetition_penalty", nazwa: "repetition_penalty", min: 1, max: 2, krok: 0.01, miejsca: 2,
    opis: "Kara za powtórzenia; 1 = brak kary. Zbyt wysoka psuje język.",
    pomoc: "Zniechęca model do powtarzania tych samych słów i zwrotów (małe modele lubią się zapętlać). 1,0 - brak kary, "
      + "1,1 - typowo. Powyżej ok. 1,3 model unika nawet potrzebnych słów i psuje gramatykę, zwłaszcza po polsku." },
];

function liczbaPl(v, miejsca) {
  return miejsca ? Number(v).toFixed(miejsca).replace(".", ",") : fmt(Math.round(v));
}

/** Buduje suwaki w kontenerze; zwraca funkcję ustawiającą wartości. przyZmianie(klucz, wartosc). */
function budujSuwaki(kontener, przedrostek, przyZmianie) {
  const pola = {};
  kontener.replaceChildren(...SUWAKI.map((s) => {
    const pole = document.createElement("div");
    pole.className = "suwak";
    pole.dataset.podpowiedz = s.pomoc; // dymek z dłuższym wyjaśnieniem (podpowiedzi.js)
    const id = `${przedrostek}-${s.klucz}`;
    const naglowek = document.createElement("div");
    naglowek.className = "suwak-naglowek";
    const etykieta = document.createElement("label");
    etykieta.className = "tekst-etykiety";
    etykieta.htmlFor = id;
    etykieta.textContent = s.nazwa;
    const wartosc = document.createElement("output");
    wartosc.htmlFor = id;
    naglowek.append(etykieta, wartosc);
    const input = document.createElement("input");
    Object.assign(input, { type: "range", id, min: s.min, max: s.max, step: s.krok });
    input.setAttribute("aria-describedby", `${id}-opis`);
    const opis = document.createElement("span");
    opis.className = "przypis";
    opis.id = `${id}-opis`;
    opis.textContent = s.opis;
    input.addEventListener("input", () => {
      wartosc.textContent = liczbaPl(input.value, s.miejsca);
      input.setAttribute("aria-valuetext", wartosc.textContent);
      przyZmianie(s.klucz, s.miejsca ? Number(input.value) : parseInt(input.value, 10));
    });
    pola[s.klucz] = { input, wartosc, s };
    pole.append(naglowek, input, opis);
    return pole;
  }));
  return (wartosci) => {
    for (const { input, wartosc, s } of Object.values(pola)) {
      if (wartosci[s.klucz] == null) continue;
      input.value = wartosci[s.klucz];
      wartosc.textContent = liczbaPl(wartosci[s.klucz], s.miejsca);
      input.setAttribute("aria-valuetext", wartosc.textContent);
    }
  };
}

// --- prompt systemowy i panel parametrów rozmowy ---

const ep = {
  tekst: $("tekst-promptu"), zmien: $("zmien-prompt"), zamknij: $("zamknij-parametry"),
  szablon: $("wybor-szablonu"), usunSzablon: $("usun-szablon"), prompt: $("prompt-rozmowy"),
  zapiszSzablon: $("zapisz-szablon"), nowySzablon: $("nowy-szablon"), nazwaSzablonu: $("nazwa-szablonu"),
  zapiszSzablonOk: $("zapisz-szablon-ok"), domyslne: $("parametry-domyslne"),
};
let szablony = [];

function pokazPrompt() {
  const prompt = stan.prompt.trim();
  ep.tekst.textContent = prompt || "brak (model dostaje tylko rozmowę)";
  ep.tekst.classList.toggle("pusty", !prompt);
  ep.tekst.title = prompt;
}

const suwakiRozmowy = budujSuwaki($("suwaki-rozmowy"), "rozmowa", (klucz, wartosc) => {
  stan.parametry[klucz] = wartosc;
  zapiszUstawieniaRozmowy();
});
/** Suwaki i przełącznik myślenia (6.5a.6) panelu parametrów rozmowy. */
function ustawSuwakiRozmowy(parametry) {
  suwakiRozmowy(parametry);
  $("rozmowa-myslenie").checked = Boolean(parametry.myslenie);
}
$("rozmowa-myslenie").addEventListener("change", (e) => {
  stan.parametry.myslenie = e.target.checked;
  zapiszUstawieniaRozmowy();
});

/** D71: parametry zalecane przez autora załadowanego modelu nadpisują domyślne w nowej rozmowie. */
function zastosujZalecane() {
  const m = stan.modele.find((x) => x.id === stan.silnik.model_id);
  const zalecane = m?.zalecane || {};
  stan.parametryZ = Object.keys(zalecane).length ? m.zalecane_z : null;
  Object.assign(stan.parametry, zalecane);
}

const NAZWY_ZALECEN = { temperature: "temperatura", top_p: "top_p", top_k: "top_k", repetition_penalty: "kara za powtórzenia" };

function wypelnijPanelParametrow() {
  ep.prompt.value = stan.prompt;
  const m = stan.modele.find((x) => x.id === stan.silnik.model_id);
  $("zrodlo-parametrow").hidden = !stan.parametryZ;
  if (stan.parametryZ && m?.zalecane) {
    $("zrodlo-parametrow").textContent = `Na start ustawiono parametry zalecane przez autora modelu (${stan.parametryZ}): `
      + Object.entries(m.zalecane).map(([k, v]) => `${NAZWY_ZALECEN[k]} ${String(v).replace(".", ",")}`).join(" · ") + ".";
  }
  wypelnijStreszczenie();
  ustawSuwakiRozmowy(stan.parametry);
  const pasujacy = szablony.find((s) => s.tresc === stan.prompt);
  ep.szablon.value = pasujacy ? String(pasujacy.id) : "";
  ep.usunSzablon.disabled = !pasujacy;
}

// --- streszczenie wcześniejszej części rozmowy (D66) ---

const es = { pole: $("streszczenie-rozmowy"), ramka: $("pole-streszczenia"), opis: $("opis-streszczenia"),
  usun: $("usun-streszczenie") };

function ustawStreszczenie(tekst, ile) {
  stan.streszczenie = tekst;
  stan.streszczono = ile;
  wypelnijStreszczenie();
}

function wypelnijStreszczenie() {
  es.ramka.hidden = !stan.streszczono;
  es.pole.value = stan.streszczenie;
  es.opis.textContent = `Model widzi je zamiast ${stan.streszczono} najstarszych wiadomości tej rozmowy. Możesz je poprawić.`;
}

function granicaStreszczenia() {
  const granica = nowy("div", "granica-streszczenia");
  granica.setAttribute("role", "note");
  const pokaz = przycisk("", "Pokaż", () => przelaczPanel(true, es.pole));
  pokaz.className = "btn btn-g btn-male";
  granica.append(nowy("span", null, "Wcześniejsze wiadomości model widzi jako streszczenie"), pokaz);
  return granica;
}

es.pole.addEventListener("input", () => {
  stan.streszczenie = es.pole.value;
  policzTokeny();
  zapiszUstawieniaRozmowy();
  renderuj();
});
es.usun.addEventListener("click", () => {
  ustawStreszczenie("", 0);
  policzTokeny();
  zapiszUstawieniaRozmowy();
  renderuj();
  ep.prompt.focus();
});

async function wczytajSzablony() {
  try { szablony = await api("/api/szablony"); } catch { szablony = []; }
  ep.szablon.replaceChildren(new Option("Własny prompt", ""), ...szablony.map((s) => new Option(s.nazwa, String(s.id))));
  wypelnijPanelParametrow();
}

function przelaczPanel(otworz = el.panelParametrow.hidden, fokus = null) {
  if (otworz) zamknijPanelDziennika();  // panele zajmują to samo miejsce
  if (otworz && typeof zamknijPanelPlikow === "function") zamknijPanelPlikow();
  el.panelParametrow.hidden = !otworz;
  el.przyciskParametrow.setAttribute("aria-expanded", String(otworz));
  el.przyciskParametrow.classList.toggle("btn-wlaczony", otworz);
  if (otworz) (fokus || ep.prompt).focus();
  else el.przyciskParametrow.focus();
}

function ustawPrompt(tekst) {
  stan.prompt = tekst;
  pokazPrompt();
  policzTokeny();
  zapiszUstawieniaRozmowy();
}

el.przyciskParametrow.addEventListener("click", () => przelaczPanel());
ep.zmien.addEventListener("click", () => przelaczPanel(true, ep.prompt));
ep.zamknij.addEventListener("click", () => przelaczPanel(false));
el.panelParametrow.addEventListener("keydown", (e) => {
  if (e.key === "Escape" && !stan.generuje) { e.stopPropagation(); przelaczPanel(false); }
});
ep.prompt.addEventListener("input", () => {
  ustawPrompt(ep.prompt.value);
  const pasujacy = szablony.find((s) => s.tresc === ep.prompt.value);
  ep.szablon.value = pasujacy ? String(pasujacy.id) : "";
  ep.usunSzablon.disabled = !pasujacy;
});
ep.szablon.addEventListener("change", () => {
  const s = szablony.find((x) => String(x.id) === ep.szablon.value);
  ep.usunSzablon.disabled = !s;
  if (!s) return;
  ep.prompt.value = s.tresc;
  ustawPrompt(s.tresc);
});
ep.usunSzablon.addEventListener("click", async () => {
  const s = szablony.find((x) => String(x.id) === ep.szablon.value);
  if (!s) return;
  const tak = await potwierdz({ tytul: `Usunąć szablon „${s.nazwa}”?`, tekst: "Rozmowy, które z niego korzystały, zachowają swój prompt.",
    tak: "Usuń", niebezpieczne: true });
  if (!tak) return;
  try { await api(`/api/szablony/${s.id}`, { method: "DELETE" }); } catch (e) { pokazBaner(e.message); }
  await wczytajSzablony();
});
ep.zapiszSzablon.addEventListener("click", () => {
  ep.nowySzablon.hidden = false;
  ep.zapiszSzablon.hidden = true;
  ep.nazwaSzablonu.value = "";
  ep.nazwaSzablonu.focus();
});
async function zapiszNowySzablon() {
  const nazwa = ep.nazwaSzablonu.value.trim();
  if (!nazwa) { ep.nazwaSzablonu.focus(); return; }
  try {
    await api("/api/szablony", { method: "POST", body: JSON.stringify({ nazwa, tresc: stan.prompt }) });
  } catch (e) {
    pokazBaner(e.message);
    return;
  }
  ep.nowySzablon.hidden = true;
  ep.zapiszSzablon.hidden = false;
  await wczytajSzablony();
  ep.zapiszSzablon.focus();
}
ep.zapiszSzablonOk.addEventListener("click", zapiszNowySzablon);
ep.nazwaSzablonu.addEventListener("keydown", (e) => {
  if (e.key === "Enter") { e.preventDefault(); zapiszNowySzablon(); }
  if (e.key === "Escape") { e.stopPropagation(); ep.nowySzablon.hidden = true; ep.zapiszSzablon.hidden = false; ep.zapiszSzablon.focus(); }
});
ep.domyslne.addEventListener("click", () => {
  stan.parametry = { ...(stan.ustawienia?.parametry || stan.ustawienia?.domyslne_parametry || {}) };
  ustawSuwakiRozmowy(stan.parametry);
  zapiszUstawieniaRozmowy();
});

// --- ustawienia (wczytanie i zastosowanie w czacie) ---

async function wczytajUstawienia() {
  try {
    stan.ustawienia = await api("/api/ustawienia");
  } catch {
    return;
  }
  const u = stan.ustawienia;
  zastosujWyglad(u.motyw, u.akcent);
  if (!stan.silnik.model_id) el.kwantyzacja.value = stan.ustawienia.kwantyzacja;
  wypelnijRodzajeRozmowy();
  renderujDziennik();
}

// --- rodzaj rozmowy (D53) ---

const NAZWY_RODZAJOW = { przyjacielska: "Przyjacielska", milosna: "Miłosna", profesjonalna: "Profesjonalna" };

/** Lista w nagłówku: imiona rozmówców z Ustawień (np. „Przyjacielska · Kuba”). */
function wypelnijRodzajeRozmowy() {
  const rodzaje = stan.ustawienia?.rodzaje || {};
  const wlasne = Object.keys(rodzaje).filter((k) => !(k in NAZWY_RODZAJOW));  // D69: własne postacie
  el.rodzaj.replaceChildren(new Option("Zwykła rozmowa", ""),
    ...Object.entries(NAZWY_RODZAJOW).map(([klucz, nazwa]) =>
      new Option(rodzaje[klucz] ? `${nazwa} · ${rodzaje[klucz].imie}` : nazwa, klucz)),
    ...wlasne.map((k) => new Option(`${rodzaje[k].nazwa || "Własna postać"} · ${rodzaje[k].imie}`, k)));
  if (stan.rodzaj && !(stan.rodzaj in NAZWY_RODZAJOW) && !(stan.rodzaj in rodzaje)) stan.rodzaj = "";  // usunięta postać
  el.rodzaj.value = stan.rodzaj;
}

el.rodzaj.addEventListener("change", () => {
  stan.rodzaj = el.rodzaj.value;
  zapiszUstawieniaRozmowy();
  policzTokeny();
});

/** Wywoływane przez ekran Ustawień po zapisaniu zmian. */
function poZmianieUstawien(u) {
  stan.ustawienia = u;
  zastosujWyglad(u.motyw, u.akcent);
  wypelnijRodzajeRozmowy();
  el.kwantyzacja.value = u.kwantyzacja;
  if (stan.rozmowaId === null && !stan.rozmowa.length) {
    stan.prompt = u.prompt;
    stan.parametry = { ...u.parametry };
    pokazPrompt();
    wypelnijPanelParametrow();
  }
  renderujDziennik();
}

// --- pole wiadomości ---

function autoRozmiar() {
  el.pole.style.height = "auto";
  el.pole.style.height = `${Math.min(el.pole.scrollHeight, 240)}px`;
}

el.formularz.addEventListener("submit", (e) => { e.preventDefault(); wyslij(); });
el.pole.addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); wyslij(); }
});
el.pole.addEventListener("input", () => { autoRozmiar(); policzTokeny(); });
el.stop.addEventListener("click", zatrzymaj);
el.nowaRozmowa.addEventListener("click", nowaRozmowa);
el.ladowanie.addEventListener("click", przelaczModel);
el.wyborModelu.addEventListener("change", aktualizujKontrolki);
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape" && stan.generuje && !document.querySelector("dialog[open]")) {
    e.preventDefault();
    zatrzymaj();
  }
});

// --- start ---

(async function start() {
  await wczytajUstawienia();
  stan.prompt = stan.ustawienia?.prompt ?? "";
  stan.parametry = { ...(stan.ustawienia?.parametry || {}) };
  pokazPrompt();
  await Promise.all([wczytajModele(), odswiezStatus(), wczytajSzablony(), odswiezListeRozmow()]);
  renderuj();
  setInterval(odswiezStatus, 1500);
})();

// --- menu w wąskim oknie (do 900 px): panel boczny wysuwany przyciskiem ---
function ustawMenu(otworz) {
  document.body.classList.toggle("menu-otwarte", otworz);
  for (const b of document.querySelectorAll(".przycisk-menu")) b.setAttribute("aria-expanded", String(otworz));
  if (otworz) $("nowa-rozmowa").focus();
}
document.addEventListener("click", (e) => {
  if (e.target.closest(".przycisk-menu")) ustawMenu(!document.body.classList.contains("menu-otwarte"));
  else if (e.target.closest(".tlo-menu, #panel-boczny a, #nowa-rozmowa")) ustawMenu(false);
});
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape" && document.body.classList.contains("menu-otwarte")) { ustawMenu(false); document.querySelector(".przycisk-menu")?.focus(); }
});
window.addEventListener("hashchange", () => ustawMenu(false));

// --- nazwa modelu w nagłówku: tekst szeryfowy z wielokropkiem, pod spodem zwykła lista wyboru ---
/** Na wąskim ekranie skraca nazwę w środku, bo modele zwykle różnią się końcówką (np. „-heretic-GGUF”). */
function skrocWSrodku(nazwa, poczatek = 15, koniec = 12) {
  const czesci = nazwa.split("-");
  if (nazwa.length <= poczatek + koniec + 4 || czesci.length < 3) return nazwa;
  let p = 0, k = czesci.length;
  while (p < k - 1 && czesci.slice(0, p + 1).join("-").length <= poczatek) p++;
  while (k - 1 > p && czesci.slice(k - 1).join("-").length <= koniec) k--;
  return k - p > 0 ? `${czesci.slice(0, Math.max(p, 1)).join("-")}-…-${czesci.slice(k).join("-")}` : nazwa;
}

function odswiezNazweModelu() {
  const opcja = el.wyborModelu.selectedOptions[0];
  const nazwa = opcja ? opcja.text.split(" · ")[0] : "Brak modelu";
  el.nazwaModelu.textContent = matchMedia("(max-width: 600px)").matches ? skrocWSrodku(nazwa) : nazwa;
  el.wyborModelu.parentElement.title = opcja?.title || opcja?.text || "";
}
el.wyborModelu.addEventListener("change", odswiezNazweModelu);

function fmtDataKrotko(iso) {
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? "" : d.toLocaleDateString("pl-PL");
}

// --- panel parametrów zamiast nagłówka: do 1320 px sama kwantyzacja (nagłówek w 2 wierszach),
// do 600 px także ładowanie i dane modelu, rozmowa na pierwszym planie ---
const waskiEkran = matchMedia("(max-width: 600px)");
const sredniEkran = matchMedia("(max-width: 1320px)");
const kontrolkiModelu = [el.kwantyzacja, el.ladowanie, document.querySelector(".dane-modelu")];
const miejscaKontrolek = kontrolkiModelu.map((k) => ({ rodzic: k.parentElement, nastepny: k.nextElementSibling }));
function rozmiescKontrolki() {
  const doPanelu = waskiEkran.matches ? kontrolkiModelu : sredniEkran.matches ? [el.kwantyzacja] : [];
  // od końca: punkt odniesienia każdego elementu (jego następny sąsiad) musi już wrócić na miejsce
  for (let i = kontrolkiModelu.length - 1; i >= 0; i--) {
    if (!doPanelu.includes(kontrolkiModelu[i])) miejscaKontrolek[i].rodzic.insertBefore(kontrolkiModelu[i], miejscaKontrolek[i].nastepny);
  }
  $("panel-model-kontrolki").append(...doPanelu);
}
waskiEkran.addEventListener("change", () => { rozmiescKontrolki(); odswiezNazweModelu(); });
sredniEkran.addEventListener("change", rozmiescKontrolki);
rozmiescKontrolki();

// --- internet (D42, D43): dziennik kroków i zgoda na wysłanie danych ---

function nowy(tag, klasa, tekst) {
  const e = document.createElement(tag);
  if (klasa) e.className = klasa;
  if (tekst != null) e.textContent = tekst;
  return e;
}

/** Tekst z podświetlonymi fragmentami (dane prywatne). Tylko węzły tekstowe - treść pochodzi od modelu. */
function zPodswietleniem(tag, klasa, tekst, fragmenty) {
  const e = nowy(tag, klasa);
  const szukane = [...new Set(fragmenty.filter(Boolean))].sort((a, b) => b.length - a.length);
  let reszta = String(tekst ?? "");
  while (reszta) {
    let gdzie = -1, co = "";
    for (const f of szukane) {
      const i = reszta.indexOf(f);
      if (i >= 0 && (gdzie < 0 || i < gdzie)) { gdzie = i; co = f; }
    }
    if (gdzie < 0) { e.append(reszta); break; }
    e.append(reszta.slice(0, gdzie), nowy("mark", null, co));
    reszta = reszta.slice(gdzie + co.length);
  }
  return e;
}

function odkodowany(url) {
  try { return decodeURIComponent(url.replace(/\+/g, " ")); } catch { return url; }
}

const tekstNaglowkow = (n) => Object.entries(n || {}).map(([k, v]) => `${k}: ${v}`).join("\n");

// stan widoku - nie trafia do zapisanej rozmowy
const otwarteKroki = new WeakSet();
let zaznaczonyKrok = null;
let wpisyDziennika = new WeakMap();  // krok -> jego <details> w panelu

/** D74: krok narzędzia plików (ma pole „plik”) - nic nie wyszło z komputera, więc nie należy do dziennika internetu. */
const krokSieci = (k) => !("plik" in k) && !("rachunek" in k);  // D112: rachunek kalkulatora to nie internet
const IKONA_RACHUNKU = '<svg class="i" viewBox="0 0 24 24" aria-hidden="true"><rect x="5" y="3" width="14" height="18" rx="2"/><path d="M8 7h8M8 12h2M14 12h2M8 16h2M14 16h2"/></svg>';
const IKONA_PLIKU = '<svg class="i" viewBox="0 0 24 24" aria-hidden="true"><path d="M6 3h8l4 4v14H6zM14 3v4h4"/></svg>';
const opisKroku = (k) => k.opis + (k.zatwierdzono ? " · zatwierdzone przez Ciebie" : "")
  + (k.odrzucono ? (k.powod === "bez decyzji" ? " · bez decyzji, nie wysłano" : " · odrzucone, nie wysłano") : "");

function widokKrokow(kroki) {
  const lista = nowy("ol", "kroki");
  lista.setAttribute("aria-label", kroki.every(krokSieci) ? "Kroki w internecie" : "Kroki narzędzi");
  for (const k of kroki) {
    const li = nowy("li");
    li.classList.toggle("nieudany", !k.ok);
    if (!krokSieci(k)) {
      const opis = nowy("span", "opis-kroku krok-pliku");
      opis.innerHTML = "rachunek" in k ? IKONA_RACHUNKU : IKONA_PLIKU;
      opis.append(opisKroku(k).replace(", nie wysłano", ", nie zapisano"));
      li.append(opis);
      lista.append(li);
      continue;
    }
    li.classList.toggle("zaznaczony", k === zaznaczonyKrok);
    if (k.url) li.title = k.url;
    const opis = nowy("button", "opis-kroku", opisKroku(k));
    opis.type = "button";
    opis.addEventListener("click", () => pokazWDzienniku(k));
    li.append(opis);
    lista.append(li);
  }
  return lista;
}

// --- dziennik internetu: panel ze wszystkimi żądaniami bieżącej rozmowy ---

function plakietkaKroku(k) {
  if (k.odrzucono) return nowy("span", "plakietka p-uwaga", k.powod === "bez decyzji" ? "BEZ DECYZJI" : "ODRZUCONE");
  return k.ok ? nowy("span", "plakietka p-ok", "OK") : nowy("span", "plakietka p-zle", "BŁĄD");
}

function widokWpisu(k, nr) {
  const szczegoly = nowy("details", "wpis");
  szczegoly.open = otwarteKroki.has(k);
  szczegoly.addEventListener("toggle", () => { if (szczegoly.open) otwarteKroki.add(k); else otwarteKroki.delete(k); });
  const podsumowanie = nowy("summary");
  // odmowę pokazuje plakietka - bez dopisku z opisKroku, który ucinał adres
  const opis = k.opis + (k.zatwierdzono ? " · zatwierdzone przez Ciebie" : "");
  podsumowanie.append(nowy("span", "opis-wpisu", `${String(nr).padStart(2, "0")}. ${opis}`), plakietkaKroku(k));
  const dziennik = nowy("div", "dziennik");
  const z = k.zadanie;
  if (z) {
    dziennik.append(nowy("div", "etykieta-dziennika", k.odrzucono ? "Żądanie (nie zostało wysłane)" : "Wysłano"),
      nowy("pre", null, `${z.metoda} ${z.url}\n${tekstNaglowkow(z.naglowki)}${z.tresc ? `\n\n${z.tresc}` : ""}`));
  }
  for (const o of k.odczyty || []) {  // automatyczne czytanie pierwszego wyniku wyszukiwania
    dziennik.append(nowy("div", "etykieta-dziennika", "Wysłano też: odczyt wyniku wyszukiwania"),
      nowy("pre", null, `${o.metoda} ${o.url}\n${tekstNaglowkow(o.naglowki)}${o.blad ? `\n\n(nie udało się: ${o.blad})` : ""}`));
  }
  if (k.odpowiedz != null) {
    const blad = !k.ok && k.odpowiedz.startsWith("Błąd");
    dziennik.append(nowy("div", "etykieta-dziennika", blad ? "Błąd" : "Odebrano (to, co przeczytał model)"),
      nowy("pre", null, blad ? k.odpowiedz.replace(/^Błąd: /, "") : k.odpowiedz));
  }
  if (!dziennik.childElementCount) {  // kroki zapisane przed dziennikiem żądań i przerwanie po limicie
    dziennik.append(nowy("p", "przypis", k.url ? `Adres: ${k.url}. Szczegóły żądania nie zostały zapisane.` : "Brak szczegółów."));
  }
  szczegoly.append(podsumowanie, dziennik);
  wpisyDziennika.set(k, szczegoly);
  return szczegoly;
}

const formaZadan = (n) => (n === 1 ? "żądanie" : [2, 3, 4].includes(n % 10) && ![12, 13, 14].includes(n % 100) ? "żądania" : "żądań");

function renderujDziennik() {
  const grupy = [];
  stan.rozmowa.forEach((w, i) => {
    const kroki = w.role === "assistant" && (w.kroki || w.meta?.kroki)?.filter(krokSieci);
    if (kroki?.length) grupy.push({ pytanie: stan.rozmowa[i - 1]?.role === "user" ? stan.rozmowa[i - 1].content : "", kroki });
  });
  // bez internetu przycisk zostaje tylko przy rozmowach, które już z niego korzystały
  el.przyciskDziennika.hidden = !stan.ustawienia?.internet && !grupy.length;
  if (el.przyciskDziennika.hidden) zamknijPanelDziennika();
  const ile = grupy.reduce((s, g) => s + g.kroki.length, 0);
  el.licznikDziennika.textContent = ile ? `${ile} ${formaZadan(ile)} w tej rozmowie · co wyszło z komputera i co wróciło` : "";
  wpisyDziennika = new WeakMap();
  el.listaDziennika.replaceChildren(...grupy.map((g, i) => {
    const sekcja = nowy("section", "grupa-dziennika");
    const pytanie = g.pytanie.replace(/\s+/g, " ").trim();
    sekcja.append(nowy("div", "etykieta-dziennika", `Pytanie ${i + 1}${pytanie ? ` · „${pytanie.slice(0, 60)}${pytanie.length > 60 ? "…" : ""}”` : ""}`),
      ...g.kroki.map((k, j) => widokWpisu(k, j + 1)));
    return sekcja;
  }));
  if (!grupy.length) el.listaDziennika.append(nowy("p", "przypis", "W tej rozmowie model nie korzystał jeszcze z internetu."));
}

function przelaczDziennik(otworz = el.panelDziennika.hidden) {
  if (!otworz) return zamknijPanelDziennika(true);
  if (!el.panelParametrow.hidden) przelaczPanel(false);
  if (typeof zamknijPanelPlikow === "function") zamknijPanelPlikow();
  el.panelDziennika.hidden = false;
  el.przyciskDziennika.setAttribute("aria-expanded", "true");
  el.przyciskDziennika.classList.add("btn-wlaczony");
  el.zamknijDziennik.focus();  // jak panel parametrów: klawiatura od razu w panelu, nie na przycisku parametrów
}

function zamknijPanelDziennika(fokus = false) {
  if (el.panelDziennika.hidden) return;
  el.panelDziennika.hidden = true;
  el.przyciskDziennika.setAttribute("aria-expanded", "false");
  el.przyciskDziennika.classList.remove("btn-wlaczony");
  zaznaczonyKrok = null;
  el.lista.querySelector(".kroki li.zaznaczony")?.classList.remove("zaznaczony");
  if (fokus) el.przyciskDziennika.focus();
}

function pokazWDzienniku(k) {
  zaznaczonyKrok = k;
  otwarteKroki.add(k);
  przelaczDziennik(true);
  renderuj();
  const wpis = wpisyDziennika.get(k);
  wpis?.scrollIntoView({ block: "nearest" });
  wpis?.querySelector("summary").focus({ preventScroll: true });
}

el.przyciskDziennika.addEventListener("click", () => przelaczDziennik());
el.zamknijDziennik.addEventListener("click", () => zamknijPanelDziennika(true));
el.panelDziennika.addEventListener("keydown", (e) => {
  if (e.key === "Escape" && !stan.generuje) { e.stopPropagation(); zamknijPanelDziennika(true); }
});

function widokZgody(w) {
  const z = w.zgoda;
  if (z.rodzaj === "zapis" && typeof widokZgodyZapisu === "function") return widokZgodyZapisu(w);  // pliki.js (D74)
  if (z.rodzaj === "media" && typeof widokZgodyMediow === "function") return widokZgodyMediow(w);  // media.js (D92)
  const prywatne = z.wykryte.length > 0;
  const fragmenty = z.wykryte.map((d) => d.fragment);
  const karta = nowy("section", `zgoda${prywatne ? " prywatne" : ""}`);
  karta.setAttribute("aria-labelledby", `zgoda-${z.id}`);
  const tylkoPliki = z.po_plikach && !z.wysyla && !prywatne;
  const tytul = nowy("h3", null, prywatne ? "Żądanie zawiera dane prywatne"
    : tylkoPliki ? "Model chce wyjść do internetu po przeczytaniu Twoich plików" : "Model chce wysłać dane");
  tytul.id = `zgoda-${z.id}`;
  karta.append(tytul, nowy("p", "zgoda-opis", z.wysyla
    ? "Bez Twojej zgody nic nie wyjdzie do internetu. Sprawdź, dokąd i co zostanie wysłane."
    : tylkoPliki ? "Model zna treść plików z folderu rozmowy, więc każde jego żądanie czeka na zgodę. Sprawdź, czy nie wynosi ich treści."
      : "To żądanie wychodzi zwykle bez pytania, ale wykryłem w nim dane, które wyglądają na prywatne."));

  const dane = nowy("dl", "zgoda-dane");
  const wiersz = (etykieta, tresc) => {
    const dd = nowy("dd");
    dd.append(tresc);
    dane.append(nowy("dt", null, etykieta), dd);
  };
  wiersz("Dokąd", zPodswietleniem("code", null, `${z.metoda} ${z.url}`, fragmenty));
  if (odkodowany(z.url) !== z.url) wiersz("Adres odkodowany", zPodswietleniem("code", null, odkodowany(z.url), fragmenty));
  if (z.zapytanie != null) wiersz("Zapytanie do wyszukiwarki", zPodswietleniem("pre", null, z.zapytanie, fragmenty));
  else if (z.tresc) wiersz("Treść", zPodswietleniem("pre", null, z.tresc, fragmenty));
  const naglowki = nowy("details");
  naglowki.append(nowy("summary", null, `${Object.keys(z.naglowki).length} nagłówków`),
    zPodswietleniem("pre", null, tekstNaglowkow(z.naglowki), fragmenty));
  wiersz("Nagłówki", naglowki);
  karta.append(dane);

  const zezwol = nowy("button", `btn ${prywatne ? "btn-niebezpieczny" : "btn-p"}`, prywatne ? "Wyślij mimo to" : "Zezwól");
  zezwol.type = "button";
  if (prywatne) {
    const lista = nowy("ul", "zgoda-wykryte");
    for (const d of z.wykryte) {
      const li = nowy("li", null, `${d.rodzaj}: `);
      li.append(nowy("mark", null, d.fragment));
      lista.append(li);
    }
    const potwierdzenie = nowy("label", "przelacznik");
    const pole = nowy("input");
    pole.type = "checkbox";
    pole.checked = Boolean(z._potwierdzone);
    pole.addEventListener("change", () => { z._potwierdzone = pole.checked; zezwol.disabled = !pole.checked; });
    potwierdzenie.append(pole, "Rozumiem, że wysyłam dane prywatne");
    karta.append(lista, potwierdzenie);
    zezwol.disabled = !z._potwierdzone;
  }
  const odrzuc = nowy("button", "btn", "Odrzuć");
  odrzuc.type = "button";
  zezwol.addEventListener("click", () => zdecyduj(w, true));
  odrzuc.addEventListener("click", () => zdecyduj(w, false));
  const akcje = nowy("div", "akcje-zgody");
  akcje.append(odrzuc, zezwol);
  karta.append(akcje);
  if (!z._pokazano) { z._pokazano = true; setTimeout(() => odrzuc.focus({ preventScroll: true })); }  // bezpieczny wybór pod Enter
  return karta;
}

async function zdecyduj(w, zezwol) {
  const id = w.zgoda?.id;
  if (!id) return;
  w.zgoda = null;
  renderuj();
  try {
    await api("/api/czat/zgoda", { method: "POST", body: JSON.stringify({ id, zezwol }) });
  } catch (e) {
    pokazBaner(e.message);
  }
}
