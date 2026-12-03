"use strict";
/* CzatAI - ekran Ustawienia. Każda zmiana zapisuje się od razu (PUT /api/ustawienia).
   Korzysta z app.js (api, gb, fmt, stan, budujSuwaki, poZmianieUstawien) i modele.js (potwierdz, fmtRozmiar, opisProfilu). */

const eu = {
  status: $("status-ustawien"), folder: $("folder-modeli"), zapiszFolder: $("zapisz-folder"), miejsce: $("miejsce-modeli"),
  maska: $("maska-tokenu"), sprawdzToken: $("sprawdz-token"), usunToken: $("usun-token"), nowyToken: $("nowy-token"),
  zapiszToken: $("zapisz-token"), maxKontekst: $("max-kontekst"), prompt: $("domyslny-prompt"), oMnie: $("o-mnie"),
  fabryczne: $("fabryczne"), sprzet: $("u-opis-sprzetu"), sprawdzSprzet: $("u-sprawdz-sprzet"), internet: $("internet"),
  oknoPrzegladarka: $("okno-przegladarka"),
};

let statusTimer = null;
function statusUstawien(tekst, blad = false) {
  eu.status.textContent = tekst;
  eu.status.classList.toggle("blad", blad);
  clearTimeout(statusTimer);
  if (!blad) statusTimer = setTimeout(() => { eu.status.textContent = ""; }, 2500);
}

async function zapiszUstawienie(zmiany, komunikatOk = "Zapisano") {
  try {
    const u = await api("/api/ustawienia", { method: "PUT", body: JSON.stringify(zmiany) });
    poZmianieUstawien(u);
    wypelnijUstawienia(u);
    statusUstawien(komunikatOk);
    return u;
  } catch (e) {
    statusUstawien(e.message, true);
    return null;
  }
}

const ustawSuwakiDomyslne = budujSuwaki($("suwaki-domyslne"), "domyslne", (klucz, wartosc) => {
  const parametry = { ...stan.ustawienia.parametry, [klucz]: wartosc };
  stan.ustawienia.parametry = parametry;
  zapiszZOpoznieniem({ parametry });
});

$("domyslne-myslenie").addEventListener("change", (e) => {  // 6.5a.6
  stan.ustawienia.parametry = { ...stan.ustawienia.parametry, myslenie: e.target.checked };
  zapiszUstawienie({ parametry: stan.ustawienia.parametry });
});

let opoznionyZapis = null;
function zapiszZOpoznieniem(zmiany) {
  clearTimeout(opoznionyZapis);
  opoznionyZapis = setTimeout(() => zapiszUstawienie(zmiany), 500);
}

function zaznacz(grupa, wartosc) {
  for (const input of document.querySelectorAll(`[data-ustawienie="${grupa}"] input`)) {
    input.checked = input.value === wartosc;
    input.closest("label").classList.toggle("on", input.checked);
  }
}

function wypelnijUstawienia(u) {
  if (document.activeElement !== eu.folder) eu.folder.value = u.folder_modeli;
  eu.maska.textContent = u.hf_token_ustawiony ? u.hf_token_maska : "nie zapisano";
  eu.maska.classList.toggle("pusty", !u.hf_token_ustawiony);
  eu.sprawdzToken.disabled = eu.usunToken.disabled = !u.hf_token_ustawiony;
  $("maska-civitai").textContent = u.civitai_klucz_ustawiony ? u.civitai_klucz_maska : "nie zapisano";
  $("maska-civitai").classList.toggle("pusty", !u.civitai_klucz_ustawiony);
  $("sprawdz-civitai").disabled = $("usun-civitai").disabled = !u.civitai_klucz_ustawiony;
  eu.maxKontekst.value = String(u.max_kontekst);
  if (document.activeElement !== eu.prompt) eu.prompt.value = u.prompt;
  if (document.activeElement !== eu.oMnie) eu.oMnie.value = u.o_mnie || "";
  ustawSuwakiDomyslne(u.parametry);
  $("domyslne-myslenie").checked = Boolean(u.parametry.myslenie);  // 6.5a.6
  zaznacz("kwantyzacja", u.kwantyzacja);
  zaznacz("motyw", u.motyw);
  zaznacz("akcent", u.akcent);
  eu.internet.checked = Boolean(u.internet);
  $("kalkulator").checked = u.kalkulator !== false;  // D112
  eu.oknoPrzegladarka.checked = Boolean(u.okno_przegladarka);
  $("ostatnia-kopia").textContent = u.ostatnia_kopia ? u.ostatnia_kopia.replace("T", " ") : "jeszcze nie utworzono";
  if (typeof wypelnijGlos === "function") wypelnijGlos(u); // glos.js
  if (typeof wypelnijRodzaje === "function") wypelnijRodzaje(u); // rodzaje.js
  if (typeof wypelnijCykliczne === "function") wypelnijCykliczne(u); // cykliczne.js
  if (typeof wypelnijWlasneGlosy === "function") wypelnijWlasneGlosy(u); // wlasne_glosy.js (D117)
  wypelnijApi(u);
}

// --- API zgodne z OpenAI (6.5a.14, D116) ---
function wypelnijApi(u) {
  const k = u.api_klucz || "";
  $("api-wlaczone").checked = Boolean(u.api_wlaczone);
  $("api-szczegoly").hidden = !u.api_wlaczone;
  $("api-adres").textContent = `${location.origin}/v1`;
  $("api-maska").textContent = k ? `${k.slice(0, 7)}${"•".repeat(12)}${k.slice(-4)}` : "brak - kliknij „Nowy klucz”";
  $("api-maska").classList.toggle("pusty", !k);
  $("api-kopiuj-klucz").disabled = !k;
  const model = stan.silnik?.model_id;
  $("api-model").textContent = model && stan.silnik.stan !== "brak" ? `${model} (bieżący)` : "nie załadowano - API odpowie błędem";
  $("api-model").classList.toggle("pusty", !model || stan.silnik.stan === "brak");
}

async function kopiujDoSchowka(tekst, komunikat) {
  try { await navigator.clipboard.writeText(tekst); statusUstawien(komunikat); } catch { statusUstawien("Nie udało się skopiować.", true); }
}

$("api-wlaczone").addEventListener("change", (e) => zapiszUstawienie({ api_wlaczone: e.target.checked },
  e.target.checked ? "API włączone" : "API wyłączone"));
$("api-kopiuj-adres").addEventListener("click", () => kopiujDoSchowka($("api-adres").textContent, "Skopiowano adres"));
$("api-kopiuj-klucz").addEventListener("click", () => kopiujDoSchowka(stan.ustawienia?.api_klucz || "", "Skopiowano klucz"));
$("api-nowy-klucz").addEventListener("click", async () => {
  if (stan.ustawienia?.api_klucz && !await potwierdz({ tytul: "Utworzyć nowy klucz?", tekst: "Programy korzystające z obecnego klucza przestaną działać, dopóki nie wpiszesz w nich nowego.", tak: "Nowy klucz", niebezpieczne: true })) return;
  try {
    const u = await api("/api/openai/klucz", { method: "POST" });
    poZmianieUstawien(u);
    wypelnijUstawienia(u);
    statusUstawien("Utworzono nowy klucz");
  } catch (e) { statusUstawien(e.message, true); }
});

async function pokazUstawienia() {
  if (!stan.ustawienia) await wczytajUstawienia();
  if (stan.ustawienia) wypelnijUstawienia(stan.ustawienia);
  if (typeof odswiezStanGlosu === "function") odswiezStanGlosu();
  odswiezLlama();
  odswiezSilnikMowy();
  if (typeof odswiezGrafikeWUstawieniach === "function") odswiezGrafikeWUstawieniach();  // studio.js (D86)
  try {
    const dane = await api("/api/modele");
    eu.miejsce.textContent = `Zajęte przez modele: ${fmtRozmiar(dane.zajete)} · wolne na dysku: ${fmtRozmiar(dane.wolne)}.`;
  } catch { eu.miejsce.textContent = ""; }
  try {
    const p = await api("/api/sprzet");
    eu.sprzet.textContent = opisProfilu(p) + (p.zmiana ? ` · Uwaga: sprzęt różni się od profilu (${p.zmiana}).` : "");
  } catch { eu.sprzet.textContent = "Nie udało się odczytać profilu sprzętu."; }
}

eu.oknoPrzegladarka.addEventListener("change", () => zapiszUstawienie({ okno_przegladarka: eu.oknoPrzegladarka.checked },
  `Od następnego uruchomienia CzatAI otworzy się ${eu.oknoPrzegladarka.checked ? "w przeglądarce" : "we własnym oknie"}`));
$("kalkulator").addEventListener("change", (e) => zapiszUstawienie({ kalkulator: e.target.checked },  // D112
  e.target.checked ? "Model liczy kalkulatorem" : "Kalkulator wyłączony"));
eu.internet.addEventListener("change", () => zapiszUstawienie({ internet: eu.internet.checked },
  eu.internet.checked ? "Model ma dostęp do internetu" : "Dostęp do internetu wyłączony"));

// --- kopia zapasowa (6.5a.1) ---
$("utworz-kopie").addEventListener("click", () => setTimeout(async () => {  // po pobraniu: nowa data „Ostatnia kopia”
  await wczytajUstawienia();
  if (stan.ustawienia) wypelnijUstawienia(stan.ustawienia);
}, 2000));
$("przywroc-kopie").addEventListener("click", () => $("plik-kopii").click());
$("plik-kopii").addEventListener("change", async (e) => {
  const plik = e.target.files[0];
  e.target.value = "";  // ten sam plik można wybrać ponownie
  if (!plik) return;
  const tak = await potwierdz({
    tytul: "Przywrócić kopię zapasową?",
    tekst: `Obecne rozmowy, szablony, postacie i ustawienia zostaną zastąpione zawartością pliku „${plik.name}”. Token, klucz Civitai i folder modeli się nie zmienią. Obecny stan zostanie przedtem zapisany w folderze dane/kopie.`,
    tak: "Przywróć",
    niebezpieczne: true,
    ikona: IK.uwaga,
  });
  if (!tak) return;
  statusUstawien("Przywracanie kopii…");
  try {
    await api("/api/kopia/przywroc", { method: "POST", body: plik });
    location.reload();
  } catch (err) {
    statusUstawien(err.message, true);
  }
});

// --- import rozmów z eksportu JSON (6.5a.3) ---
$("importuj-rozmowy").addEventListener("click", () => $("plik-importu").click());
$("plik-importu").addEventListener("change", async (e) => {
  const plik = e.target.files[0];
  e.target.value = "";
  if (!plik) return;
  try {
    const wynik = await api("/api/rozmowy/import", { method: "POST", body: await plik.text() });
    await odswiezListeRozmow();
    statusUstawien(`Zaimportowano rozmów: ${wynik.zaimportowano}`);
  } catch (err) {
    statusUstawien(`Nie udało się zaimportować pliku „${plik.name}”: ${err.message}`, true);
  }
});

// --- folder modeli ---
eu.zapiszFolder.addEventListener("click", async () => {
  const folder = eu.folder.value.trim();
  if (!folder || folder === stan.ustawienia.folder_modeli) return;
  const tak = await potwierdz({
    tytul: "Zmienić folder modeli?",
    tekst: `Nowe modele będą instalowane w „${folder}”. Modele z obecnego folderu przestaną być widoczne w aplikacji, `
      + "ale ich pliki zostaną na dysku (możesz je przenieść ręcznie).",
    tak: "Zmień folder",
    ikona: IK.folder,
  });
  if (!tak) { eu.folder.value = stan.ustawienia.folder_modeli; return; }
  if (await zapiszUstawienie({ folder_modeli: folder }, "Zapisano nowy folder modeli")) {
    await wczytajModele();
    pokazUstawienia();
  }
});
eu.folder.addEventListener("keydown", (e) => { if (e.key === "Enter") eu.zapiszFolder.click(); });

// --- token HF ---
eu.zapiszToken.addEventListener("click", async () => {
  const token = eu.nowyToken.value.trim();
  if (!token) { eu.nowyToken.focus(); return; }
  if (await zapiszUstawienie({ hf_token: token }, "Zapisano token")) eu.nowyToken.value = "";
});
eu.nowyToken.addEventListener("keydown", (e) => { if (e.key === "Enter") eu.zapiszToken.click(); });
eu.usunToken.addEventListener("click", async () => {
  const tak = await potwierdz({ tytul: "Usunąć token Hugging Face?", tekst: "Modele gated nie będą mogły być instalowane, dopóki nie dodasz tokenu ponownie.",
    tak: "Usuń token", niebezpieczne: true });
  if (tak) zapiszUstawienie({ hf_token: "" }, "Usunięto token");
});
// --- klucz API Civitai (D93) ---
$("zapisz-civitai").addEventListener("click", async () => {
  const pole = $("nowy-civitai");
  if (!pole.value.trim()) { pole.focus(); return; }
  if (await zapiszUstawienie({ civitai_klucz: pole.value.trim() }, "Zapisano klucz Civitai")) pole.value = "";
});
$("nowy-civitai").addEventListener("keydown", (e) => { if (e.key === "Enter") $("zapisz-civitai").click(); });
$("usun-civitai").addEventListener("click", async () => {
  const tak = await potwierdz({ tytul: "Usunąć klucz API Civitai?", tekst: "Modele Civitai wymagające zalogowania nie będą mogły być instalowane, dopóki nie dodasz klucza ponownie.",
    tak: "Usuń klucz", niebezpieczne: true });
  if (tak) zapiszUstawienie({ civitai_klucz: "" }, "Usunięto klucz Civitai");
});
$("sprawdz-civitai").addEventListener("click", async () => {
  const b = $("sprawdz-civitai");
  b.disabled = true;
  try {
    const w = await api("/api/ustawienia/civitai/sprawdz", { method: "POST" });
    statusUstawien(`Klucz działa · konto: ${w.konto}`);
  } catch (e) {
    statusUstawien(e.message, true);
  } finally {
    b.disabled = false;
  }
});
eu.sprawdzToken.addEventListener("click", async () => {
  eu.sprawdzToken.disabled = true;
  try {
    const w = await api("/api/ustawienia/token/sprawdz", { method: "POST" });
    statusUstawien(`Token działa · konto: ${w.konto}${w.uprawnienia ? ` · uprawnienia: ${w.uprawnienia}` : ""}`);
  } catch (e) {
    statusUstawien(e.message, true);
  } finally {
    eu.sprawdzToken.disabled = false;
  }
});

// --- przełączniki (kwantyzacja, motyw, akcent) ---
for (const grupa of document.querySelectorAll("#widok-ustawienia [data-ustawienie]")) {
  grupa.addEventListener("change", (e) => {
    const klucz = grupa.dataset.ustawienie;
    zaznacz(klucz, e.target.value);
    if (klucz === "motyw" || klucz === "akcent") {
      // podgląd od razu, zapis w tle
      zastosujWyglad(klucz === "motyw" ? e.target.value : stan.ustawienia.motyw,
        klucz === "akcent" ? e.target.value : stan.ustawienia.akcent);
    }
    zapiszUstawienie({ [klucz]: e.target.value });
  });
}

eu.maxKontekst.addEventListener("change", () => zapiszUstawienie({ max_kontekst: Number(eu.maxKontekst.value) },
  "Zapisano · działa od następnego załadowania modelu"));
eu.prompt.addEventListener("input", () => zapiszZOpoznieniem({ prompt: eu.prompt.value }));
eu.oMnie.addEventListener("input", () => zapiszZOpoznieniem({ o_mnie: eu.oMnie.value }));  // D67

eu.fabryczne.addEventListener("click", async () => {
  const u = stan.ustawienia;
  const tak = await potwierdz({
    tytul: "Przywrócić ustawienia fabryczne?",
    tekst: "Domyślny prompt i parametry dla nowych rozmów wrócą do wartości początkowych. Folder modeli, token, motyw i istniejące rozmowy się nie zmienią.",
    tak: "Przywróć",
    ikona: IK.uwaga,
  });
  if (tak) zapiszUstawienie({ prompt: u.domyslny_prompt, parametry: u.domyslne_parametry }, "Przywrócono ustawienia fabryczne");
});

// --- sprzęt ---
eu.sprawdzSprzet.addEventListener("click", async () => {
  eu.sprawdzSprzet.disabled = true;
  try {
    const p = await api("/api/sprzet/sprawdz", { method: "POST" });
    eu.sprzet.textContent = opisProfilu(p);
    pokazProfil(p); // pasek w ekranie Modele
    statusUstawien("Zapisano nowy profil sprzętu");
  } catch (e) {
    statusUstawien(e.message, true);
  } finally {
    eu.sprawdzSprzet.disabled = false;
  }
});

// --- programy z przypiętych wydań: silnik GGUF (D39) i silnik mowy (D55) ---
/** Program z przypiętego wydania (llama.cpp, audio.cpp): stan, instalacja w tle, odinstalowanie. Zwraca odświeżanie. */
function sekcjaProgramu(prefiks, adres, nazwa, skutek) {
  const e = { stan: $(`${prefiks}-stan`), instaluj: $(`${prefiks}-instaluj`), usun: $(`${prefiks}-usun`), czekam: false,
    plik: $(`${prefiks}-plik`), zPliku: $(`${prefiks}-z-pliku`), wierszPliku: $(`${prefiks}-wiersz-pliku`), skad: $(`${prefiks}-skad`) };
  const pokaz = (s) => {
    if (s.trwa) e.stan.textContent = `Pobieranie… ${fmtRozmiar(s.pobrane)} z ${fmtRozmiar(s.rozmiar)}`;
    else if (s.zainstalowany) e.stan.textContent = `Zainstalowany (wydanie ${s.wydanie}, ${s.wariant})`;
    else e.stan.textContent = s.wariant ? "Nie zainstalowano" : "Niedostępny na tym systemie";
    e.instaluj.hidden = s.zainstalowany || s.trwa || !s.wariant;
    e.usun.hidden = !s.zainstalowany || s.trwa;
    // instalacja bez internetu (D7): archiwum pobrane ręcznie, sprawdzane tymi samymi sumami SHA-256
    e.wierszPliku.hidden = e.skad.hidden = e.instaluj.hidden;
    if (s.adres) {
      const link = Object.assign(document.createElement("a"), { href: s.adres, target: "_blank", rel: "noopener noreferrer",
        textContent: `z wydania ${s.wydanie} na GitHubie` });
      e.skad.replaceChildren(`Bez internetu: pobierz na innym komputerze plik ${s.adres.split("/").pop()} (`, link,
        ") i wpisz powyżej jego pełną ścieżkę.");
    }
    if (s.blad) statusUstawien(s.blad, true);
  };
  const odswiez = async () => {
    try {
      const s = await api(`${adres}/stan`);
      pokaz(s);
      if (s.trwa) setTimeout(odswiez, 700);
      else if (e.czekam) { e.czekam = false; if (s.zainstalowany) statusUstawien(`Zainstalowano ${nazwa}`); }
    } catch (err) { e.stan.textContent = err.message; }
  };
  const instaluj = async (opcje) => {
    try {
      pokaz(await api(`${adres}/zainstaluj`, { method: "POST", ...opcje }));
      e.czekam = true;
      setTimeout(odswiez, 700);
    } catch (err) { statusUstawien(err.message, true); }
  };
  e.instaluj.addEventListener("click", () => instaluj());
  e.zPliku.addEventListener("click", () => {
    if (!e.plik.value.trim()) { statusUstawien("Podaj pełną ścieżkę do pliku zip.", true); return; }
    instaluj({ body: JSON.stringify({ plik: e.plik.value }) });
  });
  e.usun.addEventListener("click", async () => {
    const tak = await potwierdz({ tytul: `Odinstalować ${nazwa}?`, tekst: skutek, tak: "Odinstaluj", niebezpieczne: true });
    if (!tak) return;
    try { pokaz(await api(adres, { method: "DELETE" })); statusUstawien(`Odinstalowano ${nazwa}`); }
    catch (err) { statusUstawien(err.message, true); }
  });
  return odswiez;
}

const odswiezLlama = sekcjaProgramu("llama", "/api/llama", "silnik GGUF",
  "Modele GGUF przestaną się uruchamiać, dopóki nie zainstalujesz silnika ponownie.");
const odswiezSilnikMowy = sekcjaProgramu("mowa-silnik", "/api/mowa", "silnik mowy",
  "Czytanie odpowiedzi i rozmowa głosowa przestaną działać, dopóki nie zainstalujesz go ponownie.");
