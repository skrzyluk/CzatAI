"use strict";
/* CzatAI - folder roboczy rozmowy (6.5.2, D73): panel „Pliki rozmowy”, źródła pod odpowiedzią i „Zapisz w folderze”.
   Etap 1: aplikacja dokłada do pytania pasujące fragmenty plików, model niczego nie zapisuje sam.
   Korzysta z app.js (api, stan, nowy, przycisk, pokazBaner, zapiszUstawieniaRozmowy, renderuj,
   przelaczPanel, zamknijPanelDziennika) i modele.js (potwierdz). */

const IKONA_FOLDERU = '<svg class="i" viewBox="0 0 24 24" aria-hidden="true"><path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/></svg>';
const IKONA_ZAPISU = '<svg class="i" viewBox="0 0 24 24" aria-hidden="true"><path d="M5 3h11l3 3v15H5zM8 3v6h8V3M8 21v-7h8v7"/></svg>';
const STAN_PLIKU = { ok: "przeczytany", pusty: "", blad: "", za_duzy: "za duży", nieobslugiwany: "nieobsługiwany" };

const ep_ = {
  przycisk: $("przycisk-plikow"), panel: $("panel-plikow"), zamknij: $("zamknij-pliki"), folder: $("folder-plikow"),
  wybierz: $("wybierz-folder"), korzystaj: $("korzystaj-z-plikow"), lista: $("lista-plikow"), opis: $("opis-plikow"),
  odswiez: $("odswiez-pliki"), otworz: $("otworz-folder-plikow"),
  znaczenie: $("znaczenie-plikow"), znaczenieOpis: $("znaczenie-opis"), znaczenieInstaluj: $("znaczenie-instaluj"),
};

/** Stan panelu i przycisku z bieżącej rozmowy; listę plików czyta tylko przy otwartym panelu. */
function odswiezPanelPlikow() {
  ep_.folder.textContent = stan.folder || "Nie wybrano folderu";
  ep_.folder.title = stan.folder;
  ep_.korzystaj.checked = Boolean(stan.folder && stan.pliki);
  ep_.korzystaj.disabled = !stan.folder;
  ep_.odswiez.disabled = ep_.otworz.disabled = !stan.folder;
  ep_.przycisk.classList.toggle("uzywa", Boolean(folderCzatu()));
  ep_.przycisk.title = folderCzatu() ? `Pliki rozmowy: model korzysta z folderu ${stan.folder}` : "Pliki rozmowy";
  if (!ep_.panel.hidden) wczytajListePlikow();
}

let zapytanieOListe = 0;
async function wczytajListePlikow() {
  const nr = ++zapytanieOListe;  // po szybkiej zmianie rozmowy starsza odpowiedź nie nadpisze nowszej
  ep_.opis.hidden = true;
  if (!stan.folder) {
    ep_.lista.replaceChildren();
    return;
  }
  try {
    const { pliki, maks, znaczenie, model_znaczenia: model } = await api(`/api/pliki?folder=${encodeURIComponent(stan.folder)}`);
    if (nr !== zapytanieOListe) return;
    pokazZnaczenie(znaczenie, model, pliki.some((p) => p.stan === "ok"));
    ep_.lista.replaceChildren(...pliki.map((p) => {
      const li = nowy("li");
      const opis = p.stan === "ok" ? `${STAN_PLIKU.ok} · ${p.opis}` : (STAN_PLIKU[p.stan] || p.opis);
      const stanPliku = nowy("span", `stan-pliku${p.stan === "ok" ? "" : " uwaga-pliku"}`, opis);
      if (p.stan !== "ok") stanPliku.title = p.opis;
      li.append(nowy("span", "nazwa-pliku", p.plik), stanPliku);
      return li;
    }));
    const czytane = pliki.filter((p) => p.stan === "ok").length;
    ep_.opis.textContent = !pliki.length ? "Folder jest pusty. Dodaj do niego pliki i kliknij „Odśwież”."
      : `Model czyta ${czytane} z ${pliki.length} plików.` + (pliki.length >= maks ? ` Pokazano pierwsze ${maks}.` : "");
    ep_.opis.hidden = false;
  } catch (e) {
    if (nr !== zapytanieOListe) return;
    ep_.lista.replaceChildren();
    ep_.opis.textContent = e.message;
    ep_.opis.hidden = false;
  }
}

// --- wyszukiwanie po znaczeniu (D109): stan indeksu, instalacja modelu ---

let odswiezenieZnaczenia = null;
function pokazZnaczenie(z, model, saPliki) {
  clearTimeout(odswiezenieZnaczenia);
  ep_.znaczenie.hidden = !z || !saPliki;
  if (ep_.znaczenie.hidden) return;
  const instalacja = stanModeli?.instalacja || {};
  const instaluje = instalacja.rodzaj === "wektory" && ["przygotowanie", "pobiera", "weryfikacja"].includes(instalacja.stan);
  ep_.znaczenieInstaluj.hidden = z.zainstalowany || instaluje;
  ep_.znaczenieInstaluj.textContent = `Zainstaluj (${fmtRozmiar(model?.rozmiar || 0)})`;
  ep_.znaczenieOpis.textContent = instaluje ? "Wyszukiwanie po znaczeniu: instalowanie modelu…"
    : !z.zainstalowany ? "Wyszukiwanie po znaczeniu: wyłączone – pliki dobierane po słowach."
      : z.blad ? `Wyszukiwanie po znaczeniu: błąd (${z.blad}) – pliki dobierane po słowach.`
        : z.trwa ? `Indeksowanie po znaczeniu: ${z.gotowe} z ${z.wszystkie} fragmentów – do końca pliki dobierane po słowach.`
          : `Wyszukiwanie po znaczeniu: gotowe (${z.wszystkie} fragmentów).`;
  if (z.trwa || instaluje) odswiezenieZnaczenia = setTimeout(() => { if (!ep_.panel.hidden) wczytajListePlikow(); }, 2000);
}

ep_.znaczenieInstaluj.addEventListener("click", async () => {
  ep_.znaczenieInstaluj.disabled = true;
  try {
    await api("/api/wektory/zainstaluj", { method: "POST" });
    ep_.znaczenieOpis.textContent = "Wyszukiwanie po znaczeniu: instalowanie modelu…";
    ep_.znaczenieInstaluj.hidden = true;
  } catch (e) {
    pokazBaner(e.message);
  } finally {
    ep_.znaczenieInstaluj.disabled = false;
  }
});
document.addEventListener("czatai:instalacja", (e) => {  // po zakończeniu instalacji indeks rusza od razu
  if (e.detail.rodzaj === "wektory" && !["przygotowanie", "pobiera", "weryfikacja"].includes(e.detail.stan) && !ep_.panel.hidden) {
    wczytajListePlikow();
  }
});

function przelaczPanelPlikow(otworz = ep_.panel.hidden) {
  if (!otworz) return zamknijPanelPlikow(true);
  if (!el.panelParametrow.hidden) przelaczPanel(false);
  zamknijPanelDziennika();
  ep_.panel.hidden = false;
  ep_.przycisk.setAttribute("aria-expanded", "true");
  ep_.przycisk.classList.add("btn-wlaczony");
  ep_.zamknij.focus();
  wczytajListePlikow();
}

function zamknijPanelPlikow(fokus = false) {
  if (ep_.panel.hidden) return;
  ep_.panel.hidden = true;
  ep_.przycisk.setAttribute("aria-expanded", "false");
  ep_.przycisk.classList.remove("btn-wlaczony");
  if (fokus) ep_.przycisk.focus();
}

function zmienPliki(zmiany) {
  Object.assign(stan, zmiany);
  odswiezPanelPlikow();
  zapiszUstawieniaRozmowy();
  renderuj();  // „Zapisz w folderze” pod odpowiedziami pojawia się z folderem
}

async function wybierzFolder() {
  ep_.wybierz.disabled = true;
  try {
    const { folder } = await api("/api/pliki/wybierz", { method: "POST", body: JSON.stringify({ folder: stan.folder }) });
    if (folder) zmienPliki({ folder, pliki: true });  // wybór folderu = chcę z niego korzystać
  } catch (e) {
    pokazBaner(`Nie udało się otworzyć okna wyboru folderu: ${e.message}`);
  } finally {
    ep_.wybierz.disabled = false;
  }
}

/** Pod odpowiedzią: z których plików model dostał fragmenty (strony PDF wymienione). */
function widokZrodel(zrodla) {
  const pliki = new Map();
  for (const z of zrodla) {
    if (!pliki.has(z.plik)) pliki.set(z.plik, []);
    if (z.miejsce.startsWith("s. ")) pliki.get(z.plik).push(z.miejsce.slice(3));
  }
  const opis = [...pliki].map(([plik, strony]) => (strony.length ? `${plik} s. ${strony.join(", ")}` : plik)).join(" · ");
  return nowy("div", "zrodla", `Źródła: ${opis}`);
}

function przyciskZapiszWFolderze(w) {
  return przycisk(IKONA_ZAPISU, "Zapisz w folderze", () => zapiszWFolderze(w));
}

async function zapiszWFolderze(w) {
  const t = new Date(), dwa = (n) => String(n).padStart(2, "0");
  const pole = nowy("input", "pole-nazwy-pliku");
  pole.value = `odpowiedz-${t.getFullYear()}-${dwa(t.getMonth() + 1)}-${dwa(t.getDate())}-${dwa(t.getHours())}${dwa(t.getMinutes())}.md`;
  pole.setAttribute("aria-label", "Nazwa pliku");
  pole.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); pole.closest("dialog")?.close("tak"); } });
  setTimeout(() => { pole.focus(); pole.setSelectionRange(0, pole.value.lastIndexOf(".")); });
  const tak = await potwierdz({ tytul: "Zapisać odpowiedź w folderze?", tak: "Zapisz", ikona: IKONA_ZAPISU, szczegoly: pole,
    tekst: `Plik trafi do folderu ${stan.folder}. Nazwa z rozszerzeniem .md albo .txt.` });
  const nazwa = pole.value.trim();
  if (!tak || !nazwa) return;
  const zapis = { folder: stan.folder, nazwa, tresc: w.content };
  try {
    const r = await fetch("/api/pliki/zapisz", { method: "POST", headers: { "Content-Type": "application/json", ...NAGLOWEK_CZATAI },
      body: JSON.stringify(zapis) });
    if (r.status === 409) {
      const nadpisz = await potwierdz({ tytul: `Zastąpić plik „${nazwa}”?`, tak: "Zastąp", niebezpieczne: true, ikona: IKONA_ZAPISU,
        tekst: "W folderze jest już plik o tej nazwie. Jego dotychczasowa treść zostanie utracona." });
      if (!nadpisz) return;
      await api("/api/pliki/zapisz", { method: "POST", body: JSON.stringify({ ...zapis, nadpisz: true }) });
    } else if (!r.ok) {
      let dane = null;
      try { dane = await r.json(); } catch { /* brak treści */ }
      throw new Error(opisBledu(dane, r.status));
    }
    pokazBaner(`Zapisano „${nazwa}” w folderze rozmowy.`, true);
    if (!ep_.panel.hidden) wczytajListePlikow();
  } catch (e) {
    pokazBaner(`Nie udało się zapisać pliku: ${e.message}`);
  }
}

ep_.przycisk.addEventListener("click", () => przelaczPanelPlikow());
ep_.zamknij.addEventListener("click", () => zamknijPanelPlikow(true));
ep_.panel.addEventListener("keydown", (e) => {
  if (e.key === "Escape" && !stan.generuje) { e.stopPropagation(); zamknijPanelPlikow(true); }
});
ep_.wybierz.addEventListener("click", wybierzFolder);
ep_.korzystaj.addEventListener("change", () => zmienPliki({ pliki: ep_.korzystaj.checked }));
ep_.odswiez.addEventListener("click", wczytajListePlikow);
ep_.otworz.addEventListener("click", async () => {
  try {
    await api("/api/pliki/otworz", { method: "POST", body: JSON.stringify({ folder: stan.folder }) });
  } catch (e) {
    pokazBaner(e.message);
  }
});
odswiezPanelPlikow();

/** D74: karta zgody na zapis pliku przez model - nazwa do poprawienia, treść, osobne ostrzeżenie przy zastąpieniu. */
function widokZgodyZapisu(w) {
  const z = w.zgoda;
  const karta = nowy("section", `zgoda${z.istnieje ? " prywatne" : ""}`);
  karta.setAttribute("aria-labelledby", `zgoda-${z.id}`);
  const tytul = nowy("h3", null, "Model chce zapisać plik");
  tytul.id = `zgoda-${z.id}`;
  karta.append(tytul, nowy("p", "zgoda-opis", "Bez Twojej zgody nic nie zostanie zapisane."));
  const dane = nowy("dl", "zgoda-dane");
  const wiersz = (etykieta, tresc) => {
    const dd = nowy("dd");
    dd.append(tresc);
    dane.append(nowy("dt", null, etykieta), dd);
  };
  const pole = nowy("input", "pole-nazwy-zapisu");
  pole.value = z._nazwa ?? z.plik;
  pole.setAttribute("aria-label", "Nazwa pliku");
  pole.addEventListener("input", () => { z._nazwa = pole.value; odswiezPrzycisk(); });
  wiersz("Nazwa", pole);
  wiersz("Folder", nowy("code", null, stan.folder));
  wiersz("Treść", nowy("pre", "zgoda-tresc-pliku", z.tresc));
  karta.append(dane);
  const ostrzezenie = nowy("p", "zgoda-opis");
  const blad = nowy("p", "blad-zgody", z._blad || "");
  blad.setAttribute("role", "alert");
  blad.hidden = !z._blad;
  const zapisz = nowy("button", "btn");
  zapisz.type = "button";
  const odswiezPrzycisk = () => {  // zastąpienie tylko pliku, o który pytał model; inna nazwa - zwykły zapis
    const zastapi = z.istnieje && pole.value.trim() === z.plik;
    zapisz.textContent = zastapi ? "Zastąp plik" : "Zapisz";
    zapisz.className = `btn ${zastapi ? "btn-niebezpieczny" : "btn-p"}`;
    ostrzezenie.textContent = zastapi ? `Plik ${z.plik} już jest w folderze - jego treść zostanie zastąpiona.` : "";
    ostrzezenie.hidden = !zastapi;
    karta.classList.toggle("prywatne", zastapi);
  };
  odswiezPrzycisk();
  const odrzuc = nowy("button", "btn", "Odrzuć");
  odrzuc.type = "button";
  zapisz.addEventListener("click", () => zdecydujZapis(w, true, pole.value.trim()));
  odrzuc.addEventListener("click", () => zdecydujZapis(w, false));
  const akcje = nowy("div", "akcje-zgody");
  akcje.append(odrzuc, zapisz);
  karta.append(ostrzezenie, blad, akcje);
  if (!z._pokazano) { z._pokazano = true; setTimeout(() => odrzuc.focus({ preventScroll: true })); }
  return karta;
}

async function zdecydujZapis(w, zezwol, nazwa) {
  const z = w.zgoda;
  if (!z?.id) return;
  try {
    await api("/api/czat/zgoda", { method: "POST", body: JSON.stringify({ id: z.id, zezwol, ...(zezwol ? { nazwa } : {}) }) });
    w.zgoda = null;
  } catch (e) {
    if (w.zgoda === z && zezwol) z._blad = e.message;  // zła nazwa: karta zostaje do poprawienia
    else w.zgoda = null;
    pokazBaner(e.message);
  }
  renderuj();
}
