// Studio (D48, etap M1, D86): grafika z modelem w pamięci; wyjście ze Studio oddaje kartę modelowi czatu (D49).
const est = {
  form: $("studio-form"), model: $("studio-model"), opis: $("studio-opis"), negatyw: $("studio-negatyw"),
  rozmiar: $("studio-rozmiar"), kroki: $("studio-kroki"), cfg: $("studio-cfg"), liczba: $("studio-liczba"),
  ziarno: $("studio-ziarno"), generuj: $("studio-generuj"), karta: $("studio-karta"), brak: $("studio-brak"),
  siatka: $("studio-siatka"), pusto: $("studio-pusto"), wejscie: $("studio-wejscie"), wejscieObraz: $("studio-wejscie-obraz"),
  sila: $("studio-sila"), silaWartosc: $("studio-sila-wartosc"), okno: $("okno-obrazu"),
};
const stanStudia = { modele: [], obrazy: [], wejscie: null, trwa: null, timer: null, aktywne: false, otwarty: null,
  lory: [], wybraneLory: new Map() };  // M1b: zainstalowane LoRA i włączone (repo -> siła)

const adresObrazu = (id, pobierz = false) => `/api/studio/obraz/${encodeURIComponent(id)}${pobierz ? "?pobierz=1" : ""}`;
const fmtLiczba = (x) => String(x).replace(".", ",");

function obrazek(src, alt) {
  const img = wezel("img");
  img.src = src;
  img.alt = alt;
  img.loading = "lazy";
  return img;
}

// --- wejście i wyjście ze Studio ---

/** Z Modele → Zainstalowane: Studio z wybranym modelem graficznym. */
function otworzStudio(repo, rodzaj = "obraz") {
  stanStudia.wybierz = repo;
  const r = document.querySelector(`input[name="studio-rodzaj"][value="${rodzaj}"]`);
  if (r) r.checked = true;
  location.hash = "studio";
}

async function wejdzStudio() {
  stanStudia.aktywne = true;
  try {
    const [m, g] = await Promise.all([api("/api/grafika/modele"), api("/api/studio/galeria")]);
    stanStudia.modele = m.modele.filter((x) => x.kompletny);
    stanStudia.obrazy = g.obrazy;
    stanStudia.powiekszanie = g.powiekszanie;  // D120
    wypelnijModele(m.zaladowany);
    odswiezLory();
    renderujGalerie();
    const p = await api("/api/studio/postep");
    if (["queued", "generating"].includes(p.status)) sledz(p);
  } catch (e) {
    est.karta.textContent = e.message;
  }
  if (typeof pokazRodzajStudia === "function") pokazRodzajStudia();  // muzyka.js (M3)
}

async function wyjdzStudio() {
  if (!stanStudia.aktywne) return;
  stanStudia.aktywne = false;
  try {
    await api("/api/studio/zwolnij", { method: "POST" });  // karta wraca do czatu (D49)
    if (typeof odswiezStatus === "function") odswiezStatus();
  } catch { /* przy następnym wejściu */ }
}

/** D93: nazwa do pokazania - z opisu modelu albo LoRA (Civitai), inaczej z nazwy repozytorium. */
const nazwaRepo = (repo) => [...stanStudia.modele, ...(stanStudia.lory || [])].find((m) => m.repo === repo)?.nazwa || repo.split("/").pop();

function wypelnijModele(zaladowany) {
  const brak = !stanStudia.modele.length;
  est.brak.hidden = !brak;
  est.generuj.disabled = brak;
  const poprzedni = stanStudia.wybierz || est.model.value;
  const zmiana = Boolean(stanStudia.wybierz);
  stanStudia.wybierz = null;
  est.model.replaceChildren(...stanStudia.modele.map((m) => {
    const o = wezel("option", null, `${nazwaRepo(m.repo)} · ${m.nazwa_rodziny}${m.sprawdzone ? "" : " (niesprawdzone)"}`);
    o.value = m.repo;
    return o;
  }));
  if (stanStudia.modele.some((m) => m.repo === poprzedni)) est.model.value = poprzedni;
  if (zmiana || est.model.value !== poprzedni) ustawDomyslne();
  pokazKarte(zaladowany);
}

function biezacyModel() {
  return stanStudia.modele.find((m) => m.repo === est.model.value);
}

function ustawDomyslne() {
  const m = biezacyModel();
  if (!m) return;
  const u = m.ustawienia;
  est.kroki.value = u.kroki;
  est.cfg.value = u.cfg;
  const bok = `${u.rozmiar}x${u.rozmiar}`;
  if ([...est.rozmiar.options].some((o) => o.value === bok)) est.rozmiar.value = bok;
}
est.model.addEventListener("change", () => { ustawDomyslne(); stanStudia.wybraneLory.clear(); odswiezLory(); });

/** D123: powód czekania na kartę w miejscu komunikatów Studio; praca rusza sama. */
const pokazCzekanie = (co) => (t, e) => {
  est.karta.textContent = e?.czekaNa === "czat" ? `Czekam, aż model czatu skończy odpowiedź – ${co} ruszy sam.` : t;
};

const BEZ_POSTEPU_MS = 2 * 60_000;

function pokazKarte(zaladowany) {
  est.karta.textContent = zaladowany
    ? `Na karcie: ${nazwaRepo(zaladowany)} (model czatu wyładowany, wróci po wyjściu ze Studio albo po 5 min bez generowania).`
    : "Model wczyta się przy pierwszym obrazie; model czatu zwolni wtedy kartę.";
}

// --- generowanie ---

function parametry() {
  const [szerokosc, wysokosc] = est.rozmiar.value.split("x").map(Number);
  const p = { repo: est.model.value, opis: est.opis.value.trim(), negatyw: est.negatyw.value.trim(), szerokosc, wysokosc,
    kroki: Number(est.kroki.value) || null, cfg: est.cfg.value === "" ? null : Number(est.cfg.value),
    liczba: Number(est.liczba.value) || 1, ziarno: est.ziarno.value === "" ? null : Number(est.ziarno.value) };
  if (stanStudia.wejscie) Object.assign(p, { wejscie: stanStudia.wejscie, sila: Number(est.sila.value) });
  p.lora = [...stanStudia.wybraneLory].map(([repo, sila]) => ({ repo, sila }));
  return p;
}

async function generuj(p = parametry()) {
  if (!p.opis) { est.opis.focus(); return; }
  est.generuj.disabled = true;
  try {
    sledz(await czekajNaKarte(() => api("/api/studio/generuj", { method: "POST", body: JSON.stringify(p) }),
      { przycisk: est.generuj, wlasna: "grafika", pokaz: pokazCzekanie("obraz") }));
  } catch (e) {
    est.generuj.disabled = false;
    est.karta.textContent = e.anulowano ? "" : e.message;
  }
}
est.form.addEventListener("submit", (e) => { e.preventDefault(); generuj(); });

function kafelekPostepu() {
  let k = $("studio-trwa");
  if (!k) {
    k = wezel("div", "studio-kafelek studio-trwa");
    k.id = "studio-trwa";
    const podglad = wezel("div", "studio-podglad-trwa");
    const opis = wezel("span", "studio-postep", "Wczytywanie modelu…");
    const pasek = wezel("div", "postep postep-maly");
    pasek.setAttribute("role", "progressbar");
    pasek.setAttribute("aria-label", "Postęp generowania");
    pasek.append(wezel("span"));
    const anuluj = wezel("button", "btn btn-male", "Anuluj");
    anuluj.type = "button";
    anuluj.addEventListener("click", () => api("/api/studio/anuluj", { method: "POST" }).catch(() => {}));
    k.append(podglad, opis, pasek, anuluj);
    est.siatka.prepend(k);
    est.pusto.hidden = true;
  }
  return k;
}

function sledz(p) {
  clearTimeout(stanStudia.timer);
  stanStudia.trwa = p;
  const k = kafelekPostepu();
  if (["queued", "generating"].includes(p.status)) {
    est.generuj.disabled = true;
    const proc = p.krokow ? Math.round((100 * p.krok) / p.krokow) : 0;
    k.querySelector(".studio-postep").textContent = p.krok
      ? `Krok ${p.krok} z ${p.krokow}${p.liczba > 1 ? ` · obraz ${p.przebieg || 1} z ${p.liczba}` : ""}` : "Wczytywanie modelu…";
    k.querySelector(".postep span").style.width = `${proc}%`;
    k.querySelector(".postep").setAttribute("aria-valuenow", String(proc));
    if (p.podglad) k.querySelector(".studio-podglad-trwa").replaceChildren(obrazek(`data:image/png;base64,${p.podglad}`, "Podgląd w trakcie"));
    pokazKarte(p.repo);
    if (p.krok !== stanStudia.krok || !stanStudia.krokOd) Object.assign(stanStudia, { krok: p.krok, krokOd: Date.now() });
    if (Date.now() - stanStudia.krokOd > BEZ_POSTEPU_MS) est.karta.textContent = "Obraz nie robi postępu od 2 min. Możesz go anulować.";
    stanStudia.timer = setTimeout(async () => {
      try { sledz(await api("/api/studio/postep")); } catch { stanStudia.timer = setTimeout(() => sledz(p), 2000); }
    }, 500);
    return;
  }
  k.remove();
  Object.assign(stanStudia, { trwa: null, krok: null, krokOd: null });
  est.generuj.disabled = !stanStudia.modele.length;
  if (p.status === "failed") est.karta.textContent = p.blad || "Generowanie nie powiodło się.";
  else if (p.status === "cancelled") est.karta.textContent = "Anulowano.";
  else if (p.status === "completed") {
    est.karta.textContent = `Gotowe${p.czas_s ? ` w ${fmtLiczba(p.czas_s)} s` : ""}.`;
    odswiezGalerie();
  }
}

// --- obraz wejściowy (image-to-image) ---

function ustawWejscie(id) {
  stanStudia.wejscie = id;
  est.wejscie.hidden = !id;
  est.wejscieObraz.replaceChildren(...(id ? [obrazek(adresObrazu(id), "Obraz wejściowy")] : []));
}
$("studio-wejscie-usun").addEventListener("click", () => ustawWejscie(null));
est.sila.addEventListener("input", () => { est.silaWartosc.textContent = Number(est.sila.value).toFixed(2).replace(".", ","); });

// --- galeria ---

async function odswiezGalerie() {
  try {
    stanStudia.obrazy = (await api("/api/studio/galeria")).obrazy;
    renderujGalerie();
  } catch { /* zostaje poprzednia */ }
}

function renderujGalerie() {
  const trwa = $("studio-trwa");
  est.siatka.replaceChildren(...(trwa ? [trwa] : []), ...stanStudia.obrazy.map((o) => {
    const b = wezel("button", "studio-kafelek");
    b.type = "button";
    b.title = o.parametry.opis;
    b.append(obrazek(adresObrazu(o.id), o.parametry.opis));
    b.addEventListener("click", () => otworzObraz(o));
    return b;
  }));
  est.pusto.hidden = Boolean(stanStudia.obrazy.length || trwa);
}

function otworzObraz(o) {
  stanStudia.otwarty = o;
  const p = o.parametry;
  $("obraz-tytul").textContent = p.opis.length > 60 ? `${p.opis.slice(0, 60)}…` : p.opis;
  $("obraz-podtytul").textContent = `${nazwaRepo(o.repo)} · ${o.rodzina} · ${p.szerokosc}×${p.wysokosc} · `
    + `${p.kroki} kroków · CFG ${fmtLiczba(p.cfg)} · ziarno ${p.ziarno}${o.czas_s ? ` · ${fmtLiczba(o.czas_s)} s` : ""}`
    + (o.powiekszono ? ` · powiększony ×${o.powiekszono}` : "");
  const pw = $("obraz-powieksz"), zaDuzy = Math.max(p.szerokosc, p.wysokosc) * 4 > MAKS_POWIEKSZENIA;  // D120
  pw.disabled = zaDuzy;
  pw.title = zaDuzy ? `Po powiększeniu ×4 obraz przekroczyłby ${MAKS_POWIEKSZENIA} px.`
    : "Nowy obraz 4 razy większy (model Real-ESRGAN ×4); oryginał zostaje w galerii.";
  $("obraz-duzy").replaceChildren(obrazek(adresObrazu(o.id), p.opis));
  const lory = (p.lory || []).map((l) => `${nazwaRepo(l.repo)} ${fmtLiczba(l.sila)}`).join(", ");
  $("obraz-opis").textContent = [p.negatyw && `Opis negatywny: ${p.negatyw}`, lory && `LoRA: ${lory}`].filter(Boolean).join(" · ");
  $("obraz-zapisz").href = adresObrazu(o.id, true);
  $("obraz-zapisz").download = `czatai-${o.id}.png`;
  est.okno.showModal();
}

function wypelnijFormularz(p, repo) {
  if (stanStudia.modele.some((m) => m.repo === repo)) est.model.value = repo;
  est.opis.value = p.opis;
  est.negatyw.value = p.negatyw || "";
  const bok = `${p.szerokosc}x${p.wysokosc}`;
  if ([...est.rozmiar.options].some((o) => o.value === bok)) est.rozmiar.value = bok;
  est.kroki.value = p.kroki;
  est.cfg.value = p.cfg;
  stanStudia.wybraneLory = new Map((p.lory || []).filter((l) => stanStudia.lory.some((o) => o.repo === l.repo && o.zgodna))
    .map((l) => [l.repo, l.sila]));
  renderujLory();
}

$("obraz-powtorz").addEventListener("click", () => {
  const o = stanStudia.otwarty;
  est.okno.close();
  wypelnijFormularz(o.parametry, o.repo);
  est.ziarno.value = "";
  ustawWejscie(o.parametry.wejscie_id || null);
  generuj();
});
$("obraz-wejscie").addEventListener("click", () => {
  const o = stanStudia.otwarty;
  est.okno.close();
  wypelnijFormularz(o.parametry, o.repo);
  ustawWejscie(o.id);
  est.opis.focus();
});
$("obraz-usun").addEventListener("click", async () => {
  const o = stanStudia.otwarty;
  est.okno.close();
  const tak = await potwierdz({ tytul: "Usunąć obraz?", tekst: "Plik obrazu i jego opis zostaną usunięte z dysku.", tak: "Usuń", niebezpieczne: true });
  if (!tak) return;
  try {
    stanStudia.obrazy = (await api(adresObrazu(o.id), { method: "DELETE" })).obrazy;
    if (stanStudia.wejscie === o.id) ustawWejscie(null);
    renderujGalerie();
  } catch (e) { est.karta.textContent = e.message; }
});

// --- powiększanie ×4 (D120): model ESRGAN pobierany przy pierwszym użyciu ---
const MAKS_POWIEKSZENIA = 8192;

async function czekajNaInstalacjeGrafiki() {
  for (;;) {
    await new Promise((r) => setTimeout(r, 1000));
    let s;
    try { s = await api("/api/grafika/instalacja"); } catch { continue; }
    if (!s.trwa) return s;
  }
}

$("obraz-powieksz").addEventListener("click", async () => {
  const o = stanStudia.otwarty, b = $("obraz-powieksz");
  const pokazBlad = (tekst) => { $("obraz-opis").textContent = tekst; };
  if (!stanStudia.powiekszanie) {
    est.okno.close();
    const tak = await potwierdz({ tytul: "Pobrać model powiększania?", tak: "Pobierz i powiększ",
      tekst: "Real-ESRGAN ×4 · 67 MB · licencja BSD-3. Pobierany raz z Hugging Face i sprawdzany sumą SHA-256; potem powiększanie działa bez internetu." });
    otworzObraz(o);
    if (!tak) return;
    b.disabled = true;
    b.textContent = "Pobieram model…";
    try {
      await api("/api/studio/powiekszanie/instaluj", { method: "POST" });
      const s = await czekajNaInstalacjeGrafiki();
      if (s.blad) throw new Error(s.blad);
      stanStudia.powiekszanie = true;
    } catch (e) {
      pokazBlad(e.message);
      b.disabled = false;
      b.textContent = "Powiększ ×4";
      return;
    }
  }
  b.disabled = true;
  b.textContent = "Powiększam…";
  try {
    const d = await czekajNaKarte(() => api("/api/studio/powieksz", { method: "POST", body: JSON.stringify({ id: o.id }) }),
      { przycisk: b, wlasna: "grafika", pokaz: (tekst, e) => { if (tekst) pokazBlad(e?.czekaNa === "czat"  // D123
        ? "Czekam, aż model czatu skończy odpowiedź – powiększanie ruszy samo." : tekst); } });
    stanStudia.obrazy = d.obrazy;
    renderujGalerie();
    b.textContent = "Powiększ ×4";
    otworzObraz(d.obrazy.find((x) => x.id === d.nowy) || o);
  } catch (e) {
    if (e.anulowano) otworzObraz(o);  // opis obrazu zamiast powodu czekania
    else pokazBlad(e.message);
    b.disabled = false;
    b.textContent = "Powiększ ×4";
  }
});
for (const b of est.okno.querySelectorAll("[data-zamknij]")) b.addEventListener("click", () => est.okno.close());

// --- instalacja modelu graficznego (z wyszukiwarki i listy polecanych) ---

/** D93: wybór wersji i pliku modelu albo LoRA z Civitai; `zmiana(plik, rozmiar)` po każdej zmianie. */
function wyborWersji(p, zmiana) {
  const ramka = wezel("div", "wybor-wersji");
  const wersja = wezel("select", "pole-wyboru"), plik = wezel("select", "pole-wyboru");
  wersja.setAttribute("aria-label", "Wersja");
  plik.setAttribute("aria-label", "Plik");
  p.wersje.forEach((w, i) => wersja.append(Object.assign(wezel("option", null, `${w.nazwa}${i === 0 ? " (najnowsza)" : ""}${w.data ? ` · ${w.data}` : ""}`),
    { value: String(w.id), selected: w.id === p.wersja })));
  const pliki = () => {
    const w = p.wersje.find((x) => String(x.id) === wersja.value);
    const poprzedni = plik.value || p.plik;
    plik.replaceChildren(...w.pliki.map(([n, r]) => Object.assign(wezel("option", null, `${n} (${fmtRozmiar(r)})`), { value: n })));
    plik.value = w.pliki.some(([n]) => n === poprzedni) ? poprzedni : w.pliki[0][0];
  };
  const zmien = () => zmiana(plik.value, p.wersje.find((x) => String(x.id) === wersja.value).pliki.find(([n]) => n === plik.value)[1]);
  pliki();
  wersja.addEventListener("change", () => { pliki(); zmien(); });
  plik.addEventListener("change", zmien);
  for (const [etykieta, pole] of [["Wersja", wersja], ["Plik", plik]]) {
    const l = wezel("label", "etykieta-wyboru");
    l.append(etykieta, pole);
    ramka.append(l);
  }
  return { ramka, wartosc: () => ({ wersja: Number(wersja.value), plik: plik.value }) };
}

async function zainstalujGrafike(repo, plik = null) {
  let p;
  try {
    p = await api("/api/grafika/plan", { method: "POST", body: JSON.stringify({ repo, plik }) });
  } catch (e) { komunikat(e.message, true); return; }
  const nazwa = p.nazwa || repo.split("/").pop();
  const tabela = wezel("table", "tabela tabela-zwarta");
  tabela.innerHTML = '<thead><tr><th scope="col">Do pobrania</th><th scope="col" class="w-prawo">Rozmiar</th></tr></thead>';
  const tbody = wezel("tbody");
  const wiersz = (nazwa, rozmiar) => {
    const tr = wezel("tr");
    tr.append(wezel("td", null, nazwa), wezel("td", "liczba w-prawo", rozmiar ? fmtRozmiar(rozmiar) : "–"));
    tbody.append(tr);
  };
  if (!p.silnik_zainstalowany) wiersz("silnik grafiki (stable-diffusion.cpp, CUDA 12)", p.rozmiar_silnika);
  wiersz(`model: ${p.plik.split("/").pop()}`, p.rozmiar);
  const wierszModelu = tbody.lastChild;
  for (const s of p.skladniki) wiersz(s.opis, s.rozmiar);
  tabela.append(tbody);
  let szczegoly = tabela, wybor = null;
  const doPobrania = wezel("p", "przypis", `Do pobrania: ${fmtRozmiar(p.do_pobrania)}.`);
  if (p.wersje) {  // D93: Civitai - wersja i plik do wyboru, rodzinę sprawdzi serwer przy instalacji
    wybor = wyborWersji(p, (n, r) => {
      wierszModelu.firstChild.textContent = `model: ${n}`;
      wierszModelu.lastChild.textContent = fmtRozmiar(r);
      doPobrania.textContent = `Do pobrania: ${fmtRozmiar(p.do_pobrania - p.rozmiar + r)}.`;
    });
    szczegoly = wezel("div");
    szczegoly.append(wybor.ramka, tabela, doPobrania);
  }
  const tak = await potwierdz({
    tytul: `Zainstalować ${nazwa}?`, tak: "Zainstaluj", ikona: IK.pobierz, szczegoly,
    tekst: `Rodzina: ${p.nazwa_rodziny}${p.sprawdzone ? "" : " – niesprawdzona na tym komputerze (ustawienia z dokumentacji silnika)"}. `
      + "Razem z modelem potrzebne są składniki z tabeli; już pobrane pliki zostaną użyte ponownie."
      + (wybor ? "" : ` Do pobrania: ${fmtRozmiar(p.do_pobrania)}.`),
  });
  if (!tak) return;
  try {
    await api("/api/grafika/instaluj", { method: "POST", body: JSON.stringify({ repo, ...(wybor ? wybor.wartosc() : { plik: p.plik }) }) });
  } catch (e) { komunikat(e.message, true); return; }
  komunikat(p.silnik_zainstalowany ? "Instaluję model graficzny…" : `Instaluję silnik grafiki (${fmtRozmiar(p.rozmiar_silnika)}), potem model…`);
  const sprawdz = async () => {
    let s;
    try { s = await api("/api/grafika/instalacja"); } catch { setTimeout(sprawdz, 3000); return; }
    if (s.trwa) { setTimeout(sprawdz, 1500); return; }
    if (s.blad) komunikat(s.blad, true);
    else komunikat(`Zainstalowano ${nazwa}. Otwórz Studio, żeby generować obrazy.`);
    if (stanModeli.szukano) renderujWyniki();
  };
  setTimeout(sprawdz, 1500);
}

// --- Ustawienia → Grafika: stan silnika (modele graficzne odinstalowuje się w Modele → Zainstalowane) ---

async function odswiezGrafikeWUstawieniach() {
  let d;
  try { d = await api("/api/grafika/modele"); } catch (e) { $("grafika-silnik-stan").textContent = e.message; return; }
  const s = d.silnik;
  $("grafika-silnik-stan").textContent = s.zainstalowany ? `Zainstalowany (wydanie ${s.wydanie}, ${s.wariant})`
    : "Nie zainstalowano – zainstaluje się razem z pierwszym modelem graficznym";
  $("grafika-silnik-usun").hidden = !s.zainstalowany;
}
$("grafika-silnik-usun").addEventListener("click", async () => {
  const tak = await potwierdz({ tytul: "Odinstalować silnik grafiki?", tak: "Odinstaluj", niebezpieczne: true,
    tekst: "Studio przestanie generować obrazy, dopóki nie zainstalujesz modelu graficznego ponownie (silnik zainstaluje się z nim)." });
  if (!tak) return;
  try { await api("/api/grafika/silnik", { method: "DELETE" }); statusUstawien("Odinstalowano silnik grafiki"); }
  catch (e) { statusUstawien(e.message, true); }
  odswiezGrafikeWUstawieniach();
});

// --- LoRA (M1b, D89): do 3 naraz, tylko zgodne z rodziną modelu, słowo wyzwalające do opisu na kliknięcie ---
const MAKS_LORA = 3;

async function odswiezLory() {
  if (!est.model.value) { stanStudia.lory = []; renderujLory(); return; }
  try {
    stanStudia.lory = (await api(`/api/grafika/lora?model=${encodeURIComponent(est.model.value)}`)).lory.filter((o) => o.kompletny);
  } catch { stanStudia.lory = []; }
  for (const repo of stanStudia.wybraneLory.keys()) {
    if (!stanStudia.lory.some((o) => o.repo === repo && o.zgodna)) stanStudia.wybraneLory.delete(repo);
  }
  renderujLory();
}

function renderujLory() {
  const zgodne = stanStudia.lory.filter((o) => o.zgodna);
  const pelne = stanStudia.wybraneLory.size >= MAKS_LORA;
  $("studio-lory").hidden = !stanStudia.modele.length;
  $("studio-lory-lista").replaceChildren(...zgodne.map((o) => {
    const li = wezel("li");
    const nazwa = o.nazwa || o.repo.split("/").pop();
    const wlaczona = stanStudia.wybraneLory.has(o.repo);
    const pole = Object.assign(wezel("input"), { type: "checkbox", checked: wlaczona, disabled: !wlaczona && pelne });
    pole.setAttribute("aria-label", `Użyj LoRA ${nazwa}`);
    if (!wlaczona && pelne) pole.title = `Najwyżej ${MAKS_LORA} LoRA naraz`;
    pole.addEventListener("change", () => {
      if (pole.checked) stanStudia.wybraneLory.set(o.repo, 0.8); else stanStudia.wybraneLory.delete(o.repo);
      renderujLory();
    });
    const usun = przyciskM("×", "btn-g btn-male ib", () => odinstalujLore(o));
    usun.setAttribute("aria-label", `Odinstaluj LoRA ${nazwa}`);
    usun.title = "Odinstaluj LoRA";
    li.append(pole, Object.assign(wezel("span", "nazwa-lory", nazwa), { title: o.repo }));
    if (wlaczona) {
      const sila = stanStudia.wybraneLory.get(o.repo);
      const suwak = Object.assign(wezel("input"), { type: "range", min: "0", max: "1.5", step: "0.05", value: String(sila) });
      suwak.setAttribute("aria-label", `Siła LoRA ${nazwa}`);
      const wartosc = wezel("output", null, sila.toFixed(2).replace(".", ","));
      suwak.addEventListener("input", () => {
        stanStudia.wybraneLory.set(o.repo, Number(suwak.value));
        wartosc.textContent = Number(suwak.value).toFixed(2).replace(".", ",");
      });
      const s = wezel("span", "sila-lory", "siła");
      s.append(suwak, wartosc);
      li.append(s);
    } else {
      li.append(wezel("span"));
    }
    li.append(usun);
    if (wlaczona && o.slowa) {
      const slowo = wezel("span", "slowo-lory", `słowo: ${o.slowa}`);
      slowo.append(przyciskM("Dodaj do opisu", "btn-male", () => {
        if (!est.opis.value.includes(o.slowa)) est.opis.value = est.opis.value.trim() ? `${o.slowa}, ${est.opis.value}` : o.slowa;
      }));
      li.append(slowo);
    }
    return li;
  }));
}

async function odinstalujLore(o) {
  const tak = await potwierdz({ tytul: `Odinstalować LoRA ${o.nazwa || o.repo.split("/").pop()}?`, tak: "Odinstaluj", niebezpieczne: true,
    tekst: `Plik LoRA (${fmtRozmiar(o.rozmiar)}) zostanie usunięty z dysku. Obrazy w galerii zostają.` });
  if (!tak) return;
  try { await api(`/api/grafika/lora/${o.repo}`, { method: "DELETE" }); } catch (e) { est.karta.textContent = e.message; }
  stanStudia.wybraneLory.delete(o.repo);
  odswiezLory();
}

// okno „Dodaj LoRA”: LoRA z Hugging Face zgodne z rodziną wybranego modelu
const eLora = { okno: $("okno-lora"), fraza: $("lora-fraza"), status: $("lora-status"), wyniki: $("lora-wyniki") };
const zrodloLory = () => document.querySelector('input[name="lora-zrodlo"]:checked')?.value || "hf";
for (const r of document.querySelectorAll('input[name="lora-zrodlo"]')) r.addEventListener("change", () => szukajLory());

async function szukajLory() {
  eLora.status.textContent = "Szukam…";
  try {
    const d = await api(`/api/grafika/lora/szukaj?model=${encodeURIComponent(est.model.value)}&q=${encodeURIComponent(eLora.fraza.value.trim())}&zrodlo=${zrodloLory()}`);
    eLora.status.textContent = d.wyniki.length ? `${d.wyniki.length} wyników, od najczęściej pobieranych` : "Nic nie znaleziono. Zmień frazę.";
    eLora.wyniki.replaceChildren(...d.wyniki.map((w) => {
      const li = wezel("li");
      const opis = wezel("span", "opis-lory");
      opis.append(wezel("strong", null, w.nazwa));
      const pod = wezel("span", "pod-nazwa");
      pod.append(wezel("span", "autor", `${w.autor} · ${fmtIlosc(w.pobrania)} pobrań${w.slowa ? ` · słowo: ${w.slowa}` : ""}`), plakietkaLicencji(w.licencja));
      opis.append(pod);
      const link = Object.assign(wezel("a", "btn btn-male", "Strona"), { href: w.strona || `https://huggingface.co/${w.id}`, target: "_blank", rel: "noopener noreferrer" });
      const b = w.zainstalowana ? przyciskM("Zainstalowana", "btn-wylaczony") : przyciskM("Zainstaluj", "btn-p", () => zainstalujLore(w.id), IK.pobierz);
      if (w.zainstalowana) b.disabled = true;
      if (w.zrodlo === "civitai") {  // D93: miniatura bez rozmycia
        const img = Object.assign(wezel("img", "miniatura-modelu"), { src: w.miniatura || "", alt: "", loading: "lazy", referrerPolicy: "no-referrer" });
        if (!w.miniatura) img.hidden = true;
        li.append(img);
      }
      li.append(opis, link, b);
      return li;
    }));
  } catch (e) { eLora.status.textContent = e.message; }
}

async function zainstalujLore(repo) {
  let p;
  try {
    p = await api("/api/grafika/lora/plan", { method: "POST", body: JSON.stringify({ repo, model: est.model.value }) });
  } catch (e) { eLora.status.textContent = e.message; return; }
  let wybor = null, wersje = null;
  const nazwa = p.nazwa || repo.split("/").pop();
  if (p.wersje) {  // D93: Civitai - wersja i plik
    wersje = wyborWersji(p, () => {});
    wybor = wersje.ramka;
  } else if (p.kandydaci.length > 1) {  // repozytorium z kilkoma LoRA (np. różne style albo epoki treningu)
    wybor = wezel("select", "pole-wyboru");
    wybor.setAttribute("aria-label", "Plik LoRA");
    for (const [n, r] of p.kandydaci) wybor.append(Object.assign(wezel("option", null, `${n} (${fmtRozmiar(r)})`), { value: n, selected: n === p.plik }));
  }
  eLora.okno.close();
  const tak = await potwierdz({ tytul: `Zainstalować LoRA ${nazwa}?`, tak: "Zainstaluj", ikona: IK.pobierz, szczegoly: wybor,
    tekst: `Dla: ${p.nazwa_rodziny}. Do pobrania: ${fmtRozmiar(p.do_pobrania)}.${p.slowa ? ` Słowo wyzwalające: „${p.slowa}”.` : ""}`
      + (wersje ? " Wersja i plik:" : wybor ? " To repozytorium ma kilka plików – wybierz jeden:" : "") });
  if (!tak) { eLora.okno.showModal(); return; }
  try {
    await api("/api/grafika/lora/instaluj", { method: "POST", body: JSON.stringify({ repo, model: est.model.value,
      ...(wersje ? wersje.wartosc() : { plik: wybor ? wybor.value : p.plik }) }) });
  } catch (e) { est.karta.textContent = e.message; return; }
  est.karta.textContent = `Instaluję LoRA ${nazwa}…`;
  const sprawdz = async () => {
    let s;
    try { s = await api("/api/grafika/instalacja"); } catch { setTimeout(sprawdz, 2000); return; }
    if (s.trwa) { setTimeout(sprawdz, 1000); return; }
    est.karta.textContent = s.blad || `Zainstalowano LoRA ${nazwa}. Zaznacz ją, żeby jej użyć.`;
    odswiezLory();
  };
  setTimeout(sprawdz, 1000);
}

$("studio-dodaj-lora").addEventListener("click", () => {
  const m = biezacyModel();
  if (!m) return;
  $("lora-podtytul").textContent = `do modelu ${nazwaRepo(m.repo)} · ${m.nazwa_rodziny}`;
  eLora.okno.showModal();
  szukajLory();
});
$("lora-szukaj").addEventListener("submit", (e) => { e.preventDefault(); szukajLory(); });
for (const b of eLora.okno.querySelectorAll("[data-zamknij]")) b.addEventListener("click", () => eLora.okno.close());
